# LangChain Calculator

A simple calculator application built with LangChain framework that can perform mathematical calculations.

## Features

- Basic arithmetic operations (+, -, *, /)
- Complex expressions (powers, parentheses, etc.)
- Interactive mode and command-line mode
- Powered by LangChain's LLMMathChain
- Fallback mode when OpenAI API is not available

## Installation

1. Install dependencies:

```bash
pip install -r requirements.txt
```

2. (Optional) Set your OpenAI API key:

```bash
export OPENAI_API_KEY="your-api-key-here"
```

If you don't have an API key, the calculator will use a fallback mode with basic Python evaluation.

## Usage

### Interactive Mode

Run the calculator in interactive mode:

```bash
python3 calculator.py
```

Then enter expressions:

```
Enter expression: 25 + 37
Calculating: 25 + 37
Result: 62

Enter expression: 2**10
Calculating: 2**10
Result: 1024

Enter expression: (100 + 50) * 2 / 3
Calculating: (100 + 50) * 2 / 3
Result: 100.0
```

Type `exit`, `quit`, or `q` to exit.

### Command-Line Mode

Calculate a single expression:

```bash
python3 calculator.py "25 + 37"
python3 calculator.py "2**10"
python3 calculator.py "(100 + 50) * 2 / 3"
```

## Examples

```bash
# Basic operations
python3 calculator.py "10 + 20"          # 30
python3 calculator.py "100 - 35"         # 65
python3 calculator.py "8 * 7"            # 56
python3 calculator.py "144 / 12"         # 12.0

# Complex expressions
python3 calculator.py "2**8"             # 256
python3 calculator.py "(5 + 3) * 2"      # 16
python3 calculator.py "100 / 4 + 25"     # 50.0
```

## Technical Details

- Uses LangChain's `OpenAI` LLM with custom prompt templates
- Modern LangChain implementation with `langchain-openai` and `langchain-core`
- Python `eval()` fallback for basic calculations (when API key not available)
- Built with LangChain framework for extensibility

## Requirements

- Python 3.8+
- LangChain
- OpenAI API key (optional, for full functionality)

## License

MIT
