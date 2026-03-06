#!/usr/bin/env python3
"""
Flux I2I 简单调用封装
支持: 本地文件路径 / base64 / URL
"""

import requests
import base64
import re
import os
from urllib.parse import urlparse

UPLOAD_URL = "http://10.30.104.35:8000/upload/image"
API_URL = "http://10.30.104.35:8000/api/connect/workflows/flux_i2i"
T2I_API_URL = "http://10.30.104.35:8000/api/connect/workflows/flux_t2i"


def i2i_generate(image=None, image_url=None, prompt="把图中的老虎换成熊", output_path="output.png"):
    """
    图片生成接口 - 支持多种输入方式
    
    参数:
        image: 本地文件路径 或 base64 字符串
        image_url: 图片 URL (http/https)
        prompt: 提示词
        output_path: 输出文件路径
    
    返回:
        成功: 输出文件路径
        失败: 抛出异常
    """
    
    # 1. 处理输入，拿到文件内容
    if image_url:
        # URL 方式：下载图片
        print(f"[1/3] 从 URL 下载图片...")
        resp = requests.get(image_url, timeout=30)
        resp.raise_for_status()
        image_bytes = resp.content
        print(f"      下载成功: {len(image_bytes)} 字节")
        
    elif image:
        # 判断是 base64 还是文件路径
        if os.path.isfile(image):
            # 本地文件
            print(f"[1/3] 读取本地文件...")
            with open(image, "rb") as f:
                image_bytes = f.read()
            print(f"      读取成功: {len(image_bytes)} 字节")
        elif re.match(r'^data:image/', image):
            # data:image 开头的 base64
            print(f"[1/3] 解析 base64 (data URI)...")
            image_bytes = base64.b64decode(image.split(",")[1])
            print(f"      解析成功: {len(image_bytes)} 字节")
        else:
            # 纯 base64 字符串
            print(f"[1/3] 解析 base64...")
            # 自动补全 padding
            image = image.strip().replace("\n", "").replace(" ", "")
            padding = 4 - len(image) % 4
            if padding != 4:
                image += "=" * padding
            image_bytes = base64.b64decode(image)
            print(f"      解析成功: {len(image_bytes)} 字节")
    else:
        raise ValueError("必须提供 image 或 image_url 参数")
    
    # 2. 上传到服务器
    print(f"[2/3] 上传到服务器...")
    files = {"image": ("image.png", image_bytes, "image/png")}
    resp = requests.post(UPLOAD_URL, files=files, timeout=30)
    resp.raise_for_status()
    filename = resp.json()["name"]
    print(f"      上传成功: {filename}")
    
    # 3. 调用工作流
    print(f"[3/3] 调用 I2I 工作流...")
    print(f"      提示词: {prompt}")
    payload = {
        "input": {"image": filename},
        "prompt": {"value": prompt}
    }
    resp = requests.post(API_URL, json=payload, timeout=300)
    resp.raise_for_status()
    result = resp.json()
    
    if result.get("status") != "success":
        raise Exception(f"工作流执行失败: {result}")
    
    # 4. 保存结果
    image_data = result["result"]["output"]
    if "," in image_data:
        image_data = image_data.split(",")[1]
    
    output_bytes = base64.b64decode(image_data)
    
    with open(output_path, "wb") as f:
        f.write(output_bytes)
    
    print(f"      生成成功: {output_path} ({len(output_bytes)} 字节)")
    return output_path


def t2i_generate(prompt: str, output_path: str = "output.png") -> str:
    """
    文生图接口 - 根据提示词生成图片并保存到磁盘

    参数:
        prompt: 提示词文本
        output_path: 输出文件路径

    返回:
        output_path: 保存成功的文件路径

    异常:
        requests.HTTPError: HTTP 请求失败
        Exception: 响应格式异常或无图片输出
    """
    print(f"[1/2] 调用 T2I 工作流...")
    print(f"      提示词: {prompt}")

    payload = {
        "sampler": {"value": prompt}
    }
    resp = requests.post(T2I_API_URL, json=payload, timeout=300)
    resp.raise_for_status()
    result = resp.json()

    if result.get("status") != "success":
        raise Exception(f"T2I 工作流执行失败: {result}")

    image_data = result.get("result", {}).get("output")
    if not image_data:
        raise Exception(f"T2I 响应中无图片输出: {result}")

    if "," in image_data:
        image_data = image_data.split(",")[1]

    print(f"[2/2] 保存图片到 {output_path}...")
    output_bytes = base64.b64decode(image_data)

    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
    with open(output_path, "wb") as f:
        f.write(output_bytes)

    print(f"      生成成功: {output_path} ({len(output_bytes)} 字节)")
    return output_path


# ============ 使用示例 ============

if __name__ == "__main__":
    import sys
    
    print("=" * 50)
    print("Flux I2I 简单调用示例")
    print("=" * 50)
    
    # 示例 1: 本地文件
    # i2i_generate(
    #     image=r"F:\runninghub\65567d169aaf260111c04610a60f7c3f.jpg",
    #     prompt="把图中的老虎换成熊",
    #     output_path="output_local.png"
    # )
    
    # 示例 2: base64 (需要先转成 base64)
    # with open(r"F:\runninghub\65567d169aaf260111c04610a60f7c3f.jpg", "rb") as f:
    #     b64 = base64.b64encode(f.read()).decode()
    # i2i_generate(image=b64, prompt="把老虎换成兔子", output_path="output_b64.png")
    
    # 示例 3: URL
    # i2i_generate(
    #     image_url="https://example.com/tiger.jpg",
    #     prompt="把老虎换成狮子",
    #     output_path="output_url.png"
    # )
    
    # 默认运行示例 1
    print("\n运行: 本地文件示例")
    try:
        result = i2i_generate(
            image=r"F:\runninghub\65567d169aaf260111c04610a60f7c3f.jpg",
            prompt="把图中的老虎换成熊猫",
            output_path="output_simple.png"
        )
        print(f"\n[OK] 完成! 输出: {result}")
    except Exception as e:
        print(f"\n[ERROR] 错误: {e}")
    
    print("=" * 50)