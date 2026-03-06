#!/usr/bin/env python3
"""
LangChain Calculator - 基于 LangChain 框架的智能计算器

功能说明：
    - 使用 LangChain 框架集成 DeepSeek AI 模型进行数学计算
    - 支持基本运算（加减乘除）和复杂表达式（幂运算、括号等）
    - 提供交互模式和命令行模式两种使用方式
    - 当 AI 模型不可用时，自动降级到 Python eval 进行计算

使用方式：
    1. 交互模式: python3 calculator.py
    2. 命令行模式: python3 calculator.py "100 + 200"

技术栈：
    - LangChain: AI 应用开发框架
    - ChatOpenAI: LangChain 的 OpenAI 兼容接口
    - DeepSeek: 国产大语言模型
"""

# LangChain 核心组件导入
from langchain_openai import ChatOpenAI  # OpenAI 兼容的聊天模型接口
from langchain_core.prompts import ChatPromptTemplate  # 聊天提示词模板
import sys  # 系统参数，用于获取命令行参数
import re  # 正则表达式，用于提取计算结果中的数字

# ===== API 配置 =====
# DeepSeek API 密钥（生产环境应使用环境变量）
API_KEY = "sk-52bc8865199a4460bf9885f5ea3eaa98"
# DeepSeek API 基础 URL（兼容 OpenAI API 格式）
BASE_URL = "https://api.deepseek.com/v1"
# 使用的模型 ID
MODEL_ID = "deepseek-chat"

def create_calculator():
    """
    创建 LangChain 计算器实例
    
    功能：
        1. 初始化 ChatOpenAI 客户端，连接到 DeepSeek API
        2. 创建聊天提示词模板，引导 AI 模型进行数学计算
        3. 返回 LLM 实例和提示词模板供后续使用
    
    返回值：
        tuple: (llm, prompt) - LLM 实例和提示词模板
               如果初始化失败，返回 (None, None)
    
    设计说明：
        - temperature=0：确保输出的确定性，相同输入得到相同输出
        - max_tokens=256：限制返回长度，计算结果通常很短
        - 使用 ChatPromptTemplate：适配聊天模型的对话格式
    """
    try:
        # 初始化 ChatOpenAI 客户端
        # ChatOpenAI 是 LangChain 对 OpenAI Chat Completion API 的封装
        # DeepSeek API 兼容 OpenAI 格式，因此可以使用 ChatOpenAI
        llm = ChatOpenAI(
            temperature=0,        # 温度为 0，输出最确定（不随机）
            api_key=API_KEY,      # API 认证密钥
            base_url=BASE_URL,    # 自定义 API 端点（DeepSeek）
            model=MODEL_ID,       # 指定使用的模型
            max_tokens=256        # 最大生成 token 数
        )
        
        # 创建聊天提示词模板
        # ChatPromptTemplate.from_messages 构建对话格式的提示词
        # 包含 system 消息（定义角色）和 human 消息（用户输入）
        prompt = ChatPromptTemplate.from_messages([
            # system 消息：定义 AI 的角色和行为规则
            ("system", "You are a calculator. Calculate mathematical expressions and return ONLY the numerical result."),
            # human 消息：用户输入模板，{expression} 是占位符，会被实际表达式替换
            ("human", "Calculate: {expression}\n\nAnswer (number only):")
        ])
        
        # 返回初始化好的 LLM 和提示词模板
        return llm, prompt
    except Exception as e:
        # 如果初始化失败（如网络问题、API 密钥无效等），打印错误并返回 None
        print(f"Error initializing LangChain: {e}")
        return None, None


def calculate_with_langchain(expression: str, llm, prompt):
    """
    使用 LangChain 和 AI 模型计算数学表达式
    
    参数：
        expression (str): 要计算的数学表达式，如 "10 + 20"
        llm: ChatOpenAI 实例，用于调用 AI 模型
        prompt: ChatPromptTemplate 实例，用于格式化输入
    
    返回值：
        str: 计算结果（数字字符串）或错误信息
    
    工作流程：
        1. 使用 LCEL (LangChain Expression Language) 构建处理链
        2. 将表达式填入提示词模板
        3. 调用 AI 模型进行计算
        4. 从 AI 返回的文本中提取数字结果
        5. 返回计算结果
    
    设计说明：
        - 使用 | 操作符构建 LangChain 链（LCEL 语法）
        - AI 可能返回解释性文本，因此用正则提取纯数字
        - 取最后一个匹配的数字（通常是最终答案）
    """
    try:
        # 使用 LCEL (LangChain Expression Language) 构建处理链
        # prompt | llm 表示：先用 prompt 格式化输入，再传给 llm 处理
        # 这是 LangChain 的管道语法，等价于 chain = LLMChain(llm=llm, prompt=prompt)
        chain = prompt | llm
        
        # 调用处理链，传入表达式参数
        # invoke() 会自动将 {"expression": expression} 填入 prompt 的占位符
        # 返回 AI 模型的响应对象
        result = chain.invoke({"expression": expression})
        
        # 提取 AI 返回内容
        # ChatOpenAI 返回的是 AIMessage 对象，包含 content 属性
        if hasattr(result, 'content'):
            # 获取消息内容并去除首尾空格
            result_str = result.content.strip()
        else:
            # 兼容其他可能的返回格式
            result_str = str(result).strip()
        
        # 使用正则表达式从返回文本中提取数字
        # 匹配模式：可选负号 + 整数部分 + 可选小数点和小数部分
        # 例如："-123.45" 或 "100" 或 "3.14"
        numbers = re.findall(r'-?\d+\.?\d*', result_str)
        
        if numbers:
            # 返回最后一个匹配的数字（通常是计算结果）
            # AI 可能会说 "The result is 200"，我们提取 "200"
            return numbers[-1]
        
        # 如果没有找到数字，返回原始文本
        return result_str
    except Exception as e:
        # 捕获所有异常并返回错误信息
        return f"Error: {e}"


def calculate_fallback(expression: str):
    """
    降级计算方法：使用 Python 的 eval 函数进行计算
    
    参数：
        expression (str): 要计算的数学表达式
    
    返回值：
        str: 计算结果或错误信息
    
    使用场景：
        - AI API 不可用时的备用方案
        - 简单表达式的快速计算
        - 不需要网络连接的离线计算
    
    安全措施：
        - 只允许数字和基本运算符，防止代码注入
        - 不支持函数调用、变量赋值等复杂操作
    
    注意事项：
        ⚠️ eval() 在生产环境需要谨慎使用
        当前实现有基本的白名单过滤，但不是完全安全的
        仅用于教学和受控环境
    """
    try:
        # 安全检查：定义允许的字符白名单
        # 只允许数字(0-9)、运算符(+-*/)、括号()、小数点(.)、逗号(,)、空格
        allowed_chars = set("0123456789+-*/()., ")
        
        # 检查表达式中的每个字符是否都在白名单中
        if not all(c in allowed_chars for c in expression):
            # 如果包含不允许的字符，返回错误
            # 这可以防止恶意代码注入，如：__import__('os').system('rm -rf /')
            return "Error: Invalid characters in expression"
        
        # 使用 Python 内置的 eval() 函数计算表达式
        # eval() 会将字符串作为 Python 表达式执行
        # 例如：eval("10 + 20") 返回 30
        result = eval(expression)
        
        # 将结果转换为字符串返回
        return str(result)
    except Exception as e:
        # 捕获所有异常（如语法错误、除零错误等）
        return f"Error: {e}"


def main():
    """
    交互式计算器主函数
    
    功能：
        - 显示欢迎界面和使用说明
        - 进入循环，持续接收用户输入
        - 调用 AI 或降级方法进行计算
        - 显示计算结果
        - 处理用户退出和异常情况
    
    交互流程：
        1. 显示欢迎信息和支持的操作
        2. 初始化 LangChain 计算器
        3. 循环获取用户输入
        4. 判断是否退出
        5. 计算并显示结果
        6. 捕获 Ctrl+C 优雅退出
    """
    # 打印欢迎界面
    print("=" * 60)
    print("LangChain Calculator")
    print("=" * 60)
    print("A simple calculator powered by LangChain framework")
    
    # 显示支持的操作类型
    print("\nSupported operations:")
    print("  - Basic: +, -, *, /")                    # 基本运算
    print("  - Complex: powers (2**3), parentheses")  # 复杂表达式
    
    # 显示退出说明
    print("\nType 'exit' or 'quit' to exit")
    print("=" * 60)
    print()
    
    # 初始化计算器（LLM 和提示词模板）
    llm, prompt = create_calculator()
    
    # 主循环：持续接收用户输入
    while True:
        try:
            # 获取用户输入的数学表达式，并去除首尾空格
            expression = input("Enter expression: ").strip()
            
            # 检查是否为退出命令
            if expression.lower() in ['exit', 'quit', 'q']:
                print("\nGoodbye!")
                break  # 跳出循环，结束程序
            
            # 跳过空输入
            if not expression:
                continue  # 回到循环开始，等待下一次输入
            
            # 显示正在计算的表达式
            print(f"\nCalculating: {expression}")
            
            # 判断使用哪种计算方式
            if llm and prompt:
                # 如果 LangChain 初始化成功，使用 AI 计算
                result = calculate_with_langchain(expression, llm, prompt)
            else:
                # 否则使用降级方法（Python eval）
                result = calculate_fallback(expression)
            
            # 显示计算结果
            print(f"Result: {result}\n")
            
        except KeyboardInterrupt:
            # 捕获 Ctrl+C 中断信号，优雅退出
            print("\n\nInterrupted by user. Goodbye!")
            break
        except Exception as e:
            # 捕获其他所有异常，显示错误信息但不退出程序
            print(f"Error: {e}\n")


if __name__ == "__main__":
    """
    程序入口点
    
    运行模式：
        1. 命令行模式：python3 calculator.py "100 + 200"
           - 计算单个表达式并立即退出
           - 适合脚本调用或快速计算
        
        2. 交互模式：python3 calculator.py
           - 进入交互式界面，可连续计算多个表达式
           - 适合人工操作和测试
    
    判断逻辑：
        - 检查 sys.argv 长度
        - 如果有参数：命令行模式
        - 如果无参数：交互模式
    """
    
    # 检查是否有命令行参数（除了脚本名本身）
    # sys.argv[0] 是脚本名，sys.argv[1:] 是用户传入的参数
    if len(sys.argv) > 1:
        # ===== 命令行模式 =====
        
        # 将所有参数拼接成一个表达式
        # 例如：python3 calculator.py "100 + 200" 或 python3 calculator.py 100 + 200
        # sys.argv[1:] 是 ["100", "+", "200"]
        # " ".join() 后得到 "100 + 200"
        expression = " ".join(sys.argv[1:])
        
        # 初始化计算器
        llm, prompt = create_calculator()
        
        # 根据初始化结果选择计算方式
        if llm and prompt:
            # 使用 LangChain AI 计算
            result = calculate_with_langchain(expression, llm, prompt)
        else:
            # 使用降级方法计算
            result = calculate_fallback(expression)
        
        # 输出结果（适合管道和脚本处理）
        print(f"Expression: {expression}")
        print(f"Result: {result}")
    else:
        # ===== 交互模式 =====
        # 没有命令行参数，进入交互式界面
        main()
