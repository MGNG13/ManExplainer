#!/usr/bin/env python3
"""
ManExplainer v2.0.0 - Single-file edition
Consulta documentación de comandos Linux con IA (Gemini).

Uso:
    export GEMINI_API_KEY="tu-api-key"
    python3 manexplainer.py --command "ls -la" --query "Qué significan las columnas?"

Dependencias:
    pip install google-genai rich
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import shutil
import subprocess
import sys
import time
from collections.abc import AsyncGenerator, Callable
from dataclasses import dataclass
from typing import Final, TypeVar

from google import genai
from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.text import Text

T = TypeVar("T")

# =============================================================================
# EXCEPCIONES
# =============================================================================

class ManExplainerError(Exception):
    """Base exception."""
    pass


class ConfigurationError(ManExplainerError):
    """Error en configuración."""
    pass


class CommandError(ManExplainerError):
    """Error al ejecutar comando o leer man page."""
    def __init__(self, message: str, stderr: str | None = None) -> None:
        super().__init__(message)
        self.stderr = stderr


class GeminiAPIError(ManExplainerError):
    """Error en la comunicación con Gemini."""
    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class MaxRetriesExceededError(GeminiAPIError):
    """Se agotaron los reintentos."""
    pass


# =============================================================================
# CONFIGURACIÓN
# =============================================================================

@dataclass(frozen=True)
class Config:
    """Configuración de la aplicación desde variables de entorno."""
    gemini_api_key: str
    gemini_model: str = "gemini-3.5-flash"
    max_retries: int = 3
    max_man_lines: int = 2500
    max_cmd_lines: int = 1000
    request_timeout: int = 60
    retry_base_delay: float = 2.0
    stream_output: bool = True

    @classmethod
    def from_env(cls) -> Config:
        """Carga configuración desde el entorno con validación."""
        api_key = os.getenv("GEMINI_API_KEY", "").strip()
        if not api_key:
            raise ConfigurationError(
                "Falta GEMINI_API_KEY. Exporta la variable:\n"
                "  export GEMINI_API_KEY='tu-api-key-de-google'"
            )
        if len(api_key) < 20 or not api_key.startswith("AIzaSy"):
            raise ConfigurationError("GEMINI_API_KEY no parece válida")

        def _int(var: str, default: int, low: int, high: int) -> int:
            val = int(os.getenv(var, default))
            if not (low <= val <= high):
                raise ConfigurationError(f"{var} debe estar entre {low} y {high}")
            return val

        def _float(var: str, default: float, low: float) -> float:
            val = float(os.getenv(var, default))
            if val < low:
                raise ConfigurationError(f"{var} debe ser >= {low}")
            return val

        return cls(
            gemini_api_key=api_key,
            gemini_model=os.getenv("GEMINI_MODEL", "gemini-3.5-flash"),
            max_retries=_int("MAX_RETRIES", 3, 1, 10),
            max_man_lines=_int("MAX_MAN_LINES", 2500, 100, 100_000),
            max_cmd_lines=_int("MAX_CMD_LINES", 1000, 50, 50_000),
            request_timeout=_int("REQUEST_TIMEOUT", 60, 10, 600),
            retry_base_delay=_float("RETRY_BASE_DELAY", 2.0, 0.1),
            stream_output=os.getenv("STREAM_OUTPUT", "true").lower() != "false",
        )


_CONFIG: Config | None = None


def get_config() -> Config:
    global _CONFIG
    if _CONFIG is None:
        _CONFIG = Config.from_env()
    return _CONFIG


# =============================================================================
# UTILIDADES
# =============================================================================

def truncate_lines(
    text: str,
    max_lines: int,
    suffix: str = "\n\n[Output truncated because it was too long.]",
) -> str:
    """Trunca texto si excede líneas máximas."""
    lines = text.split("\n")
    if len(lines) <= max_lines:
        return text
    return "\n".join(lines[:max_lines]) + suffix


def setup_logging(level: int = logging.INFO) -> None:
    logging.basicConfig(
        level=level,
        format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%H:%M:%S",
    )


async def async_retry(
    func: Callable[..., T],
    max_retries: int,
    base_delay: float,
    exceptions: tuple[type[Exception], ...] = (Exception,),
    on_retry: Callable[[int, Exception], None] | None = None,
) -> T:
    """Ejecuta coroutine con retry y backoff exponencial."""
    last_exception: Exception | None = None
    for attempt in range(1, max_retries + 1):
        try:
            return await func()
        except exceptions as e:
            last_exception = e
            logging.getLogger(__name__).warning("Intento %d/%d falló: %s", attempt, max_retries, e)
            if on_retry:
                on_retry(attempt, e)
            if attempt < max_retries:
                delay = base_delay * (2 ** (attempt - 1))
                await asyncio.sleep(delay)
    raise MaxRetriesExceededError(
        f"Falló después de {max_retries} intentos: {last_exception}"
    ) from last_exception


# =============================================================================
# SEGURIDAD / COMANDOS
# =============================================================================

BLOCKED_COMMANDS: Final[frozenset[str]] = frozenset({
    "rm", "dd", "mkfs", "fdisk", "format", "del", "rd",
    ">", ">>", "|", "sudo", "su", "chmod", "chown", "sh", "bash",
})


def _validate_command(command: list[str]) -> None:
    if not command:
        raise CommandError("Comando vacío")
    cmd_name = command[0].strip().lower()
    if cmd_name in BLOCKED_COMMANDS:
        raise CommandError(
            f"El comando '{cmd_name}' está bloqueado por seguridad. "
            f"Usa: manexplainer --command {cmd_name} --query ..."
        )


def run_command(command: list[str]) -> str:
    """Ejecuta comando del sistema y retorna stdout."""
    _validate_command(command)
    cmd_str = " ".join(command)
    cfg = get_config()
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        if result.returncode != 0:
            raise CommandError(
                f"Comando '{cmd_str}' falló (código {result.returncode})",
                stderr=result.stderr,
            )
        return truncate_lines(result.stdout, cfg.max_cmd_lines)
    except subprocess.TimeoutExpired:
        raise CommandError(f"Timeout ejecutando '{cmd_str}'")
    except FileNotFoundError:
        raise CommandError(f"Comando no encontrado: {command[0]}")
    except OSError as e:
        raise CommandError(f"Error de sistema: {e}") from e


def get_man_page(command_name: str) -> str:
    """Obtiene man page de un comando."""
    if not shutil.which("man"):
        raise CommandError("'man' no está instalado")
    cfg = get_config()
    try:
        result = subprocess.run(
            ["man", command_name],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        if result.returncode != 0:
            raise CommandError(
                f"No se encontró manual para '{command_name}'",
                stderr=result.stderr.strip(),
            )
        return truncate_lines(result.stdout, cfg.max_man_lines)
    except subprocess.TimeoutExpired:
        raise CommandError(f"Timeout leyendo man page de '{command_name}'")
    except OSError as e:
        raise CommandError(f"Error leyendo man page: {e}") from e


# =============================================================================
# GEMINI CLIENT
# =============================================================================

class GeminiClient:
    """Cliente async para Gemini Live API."""

    def __init__(self) -> None:
        cfg = get_config()
        self._client = genai.Client(api_key=cfg.gemini_api_key)
        self._model = cfg.gemini_model
        self._max_retries = cfg.max_retries
        self._base_delay = cfg.retry_base_delay
        self._config = {"response_modalities": ["TEXT"]}

    async def _connect_and_stream(self, prompt: str) -> AsyncGenerator[str, None]:
        """Conecta y hace yield de chunks de texto."""
        cfg = get_config()
        try:
            async with asyncio.timeout(cfg.request_timeout):
                async with self._client.aio.live.connect(
                    model=self._model,
                    config=self._config,
                ) as session:
                    await session.send_client_content(
                        turns={"role": "user", "parts": [{"text": prompt}]},
                        turn_complete=True,
                    )
                    async for response in session.receive():
                        if response.text is not None:
                            yield response.text
        except asyncio.TimeoutError:
            raise GeminiAPIError(
                f"Timeout después de {cfg.request_timeout}s",
                status_code=408,
            )
        except Exception as e:
            raise GeminiAPIError(f"Error en comunicación con Gemini: {e}") from e

    async def generate(self, prompt: str) -> str:
        """Genera respuesta completa con retry."""
        chunks: list[str] = []

        async def _attempt() -> str:
            chunks.clear()
            async for chunk in self._connect_and_stream(prompt):
                chunks.append(chunk)
            return "".join(chunks)

        return await async_retry(
            _attempt,
            max_retries=self._max_retries,
            base_delay=self._base_delay,
            exceptions=(GeminiAPIError,),
        )

    async def stream(self, prompt: str) -> AsyncGenerator[str, None]:
        """Stream en tiempo real."""
        async for chunk in self._connect_and_stream(prompt):
            yield chunk


# =============================================================================
# PROMPTS
# =============================================================================

SYSTEM_INSTRUCTION: Final[str] = (
    "Eres un experto en sistemas Linux/Unix. Responde de forma concisa, "
    "técnica y precisa. Usa terminología correcta. Sé directo y evita "
    "introducciones innecesarias."
)


def build_command_prompt(command: str, output: str, query: str) -> str:
    return f"""{SYSTEM_INSTRUCTION}

Tengo la siguiente salida del comando `{command}`:

{output}

Mi pregunta es: {query}

Responde en español, técnico y conciso."""


def build_man_prompt(command: str, man_text: str, query: str) -> str:
    return f"""{SYSTEM_INSTRUCTION}

Tengo el siguiente manual de Linux para el comando `{command}`:

{man_text}

Mi pregunta es: {query}

Responde en español, técnico y conciso."""


# =============================================================================
# FORMATTER (UI)
# =============================================================================

console: Final[Console] = Console()


def clear_screen() -> None:
    console.clear()
    console.print("[bold green]~ ManExplainer v2.0.0 ~[/bold green]\n")


def print_status(message: str, delay: float = 0.5) -> None:
    console.print(f"[dim]{message}[/dim]")
    if delay > 0:
        time.sleep(delay)


def print_error(message: str) -> None:
    console.print(Panel(Text(message, style="bold red"), title="Error", border_style="red"))


def print_response(markdown_text: str) -> None:
    console.print(Markdown(markdown_text))


def print_elapsed_time(start_time: float) -> None:
    elapsed = time.time() - start_time
    console.print(f"\n[bold green]⏱ Tiempo de respuesta:[/bold green] {elapsed:.2f} segundos\n")


def print_help() -> None:
    clear_screen()
    console.print("[bold]ManExplainer[/bold] - Consulta documentación de comandos con IA\n")
    console.print("Uso:")
    console.print("  python3 manexplainer.py --command COMANDO --query PREGUNTA")
    console.print("\nEjemplos:")
    console.print("  python3 manexplainer.py --command 'ls -la' --query 'Qué significan las columnas?'")
    console.print("  python3 manexplainer.py --command grep --query 'Cómo busco en múltiples archivos?'")
    console.print("\nConfiguración:")
    console.print("  export GEMINI_API_KEY='tu-api-key'")


# =============================================================================
# CLI
# =============================================================================

APP_NAME: Final[str] = "manexplainer"


def create_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=APP_NAME,
        description="Consulta documentación de comandos Linux con IA.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Ejemplos:
  %(prog)s --command 'ls -la' --query 'Qué significan las columnas?'
  %(prog)s --command grep --query 'Cómo busco en múltiples archivos?'

Configuración:
  export GEMINI_API_KEY='tu-api-key-de-google'
        """,
    )
    parser.add_argument("--command", required=True, help="Comando a analizar")
    parser.add_argument("--query", required=True, help="Pregunta para la IA")
    parser.add_argument("--no-stream", action="store_true", help="Desactiva streaming")
    parser.add_argument("--verbose", "-v", action="store_true", help="Logs detallados")
    return parser


async def run_async(args: argparse.Namespace, start_time: float) -> int:
    command_parts = args.command.split()
    command_name = command_parts[0]

    clear_screen()
    print_status("Leyendo documentación...")

    try:
        if len(command_parts) > 1:
            output = run_command(command_parts)
            prompt = build_command_prompt(args.command, output, args.query)
        else:
            man_text = get_man_page(command_name)
            prompt = build_man_prompt(command_name, man_text, args.query)
    except CommandError as e:
        print_error(str(e))
        if e.stderr:
            console.print(f"[red]Stderr: {e.stderr}[/red]")
        return 1

    clear_screen()
    print_status("Analizando tu pregunta...\n")

    client = GeminiClient()
    full_response: list[str] = []

    try:
        if args.no_stream:
            response = await client.generate(prompt)
            clear_screen()
            print_response(response)
        else:
            async for chunk in client.stream(prompt):
                print(chunk, end="", flush=True)
                full_response.append(chunk)
            print()
            clear_screen()
            print_response("".join(full_response))
    except GeminiAPIError as e:
        print_error(f"Error de API: {e}")
        return 1

    print_elapsed_time(start_time)
    return 0


def main() -> int:
    start_time = time.time()

    if len(sys.argv) == 1:
        print_help()
        return 0

    parser = create_parser()
    args = parser.parse_args()

    setup_logging(logging.DEBUG if args.verbose else logging.INFO)

    try:
        get_config()
    except ConfigurationError as e:
        print_error(str(e))
        return 1

    try:
        return asyncio.run(run_async(args, start_time))
    except KeyboardInterrupt:
        console.print("\n[yellow]Cancelado por usuario.[/yellow]")
        return 130
    except ManExplainerError as e:
        print_error(str(e))
        return 1
    except Exception as e:
        logging.getLogger(__name__).exception("Error inesperado")
        print_error(f"Error inesperado: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
