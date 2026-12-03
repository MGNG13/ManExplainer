# 🚀 ManExplainer - Your AI-powered terminal assistant

![ManExplainer Demo](manexplainer.png)

## Real examples
**1.**
![ManExplainer Preview 1](1.png)

**2.**
![ManExplainer Preview 2](2.png)


> ***ManExplainer** is your technical assistant 🤖 that combines the power of Linux manuals (`man`) with Gemini's artificial intelligence to give you clear, accurate explanations in real time ⚡*

## 🌟 Key features
- 📖 **Seamless integration** with Linux manuals (`man`)
- 🤖 **Smart explanations** powered by Gemini AI
- ⚡ **Direct execution** of complex commands
- 🔄 **Automatic retries** (3 attempts)
- ⏱️ **Configurable timeout** (30 seconds)
- 📊 **Markdown rendering** in the console
- 🎨 **Colorful interface** with rich.console

## 📋 System requirements
- Python 3.10+ (3.11+ recommended)
- A [Google Gemini](https://aistudio.google.com/) account
- `sudo` permissions for global installation
- Dependencies: `rich`, `google-genai`

## ⚙️ Initial setup
1. Get your API key from [Google AI Studio](https://aistudio.google.com/)
2. Edit `manexplainer.py`:
```python
api_key = "YOUR_GEMINI_API_KEY"  # 🔑 Line 83
```
3. *Save your changes*

## 🛠️ Step-by-step installation

```bash
# 1️⃣ Clone the repository
git clone https://github.com/MGNG13/manexplainer.git
cd manexplainer

# 2️⃣ Install dependencies
pip install -r requirements.txt

# 3️⃣ Install as a global command (requires sudo)
python3 manexplainer.py install
```

## 🚀 Basic usage

```bash
# Basic format
manexplainer --command [COMMAND] --query [QUESTION]

# Use quotes for multiple arguments
manexplainer --command "command -with -arguments" --query "your question?"
```

### 💡 Practical examples

```bash
# 1️⃣ Question about a basic command
manexplainer --command ls --query "How do I list hidden files?"

# 2️⃣ Analyzing a command's output
manexplainer --command "ls -l /tmp" --query "What does the fourth numeric field mean?"

# 3️⃣ Complex command with multiple flags
manexplainer --command "grep -rnw '/var/log' -e 'error'" --query "Explain each parameter used"

# 4️⃣ Advanced question about permissions
manexplainer --command chmod --query "How do I set 755 permissions recursively?"
```

## 🎥 Video demo
[📹 Watch the full demo](manexplainer.mkv) *(Click to watch the video)*

## 🚨 Troubleshooting

### 🔧 Installation errors
```bash
# If permissions fail:
chmod +x manexplainer.py
sudo python3 manexplainer.py install
```

### 🌐 API connection issues
- Check your Internet connection
- Review your quota in [Google AI Studio](https://aistudio.google.com/)
- Make sure your API key is correct

### 🐍 Python errors
- Upgrade pip: `python3 -m pip install --upgrade pip`
- Reinstall dependencies: `pip install -r requirements.txt --force-reinstall`

## 📜 License
📄 MIT License - See [LICENSE](LICENSE) for full details

> **💡 Important note:** Response quality depends on the Gemini model and on how you phrase your question. Be specific for better results! 🎯
