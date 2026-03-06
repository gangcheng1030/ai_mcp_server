def get_weather(city: str) -> str:
    # 提取当前天气状况
    weather_desc = "Sunny"
    temp_c = "25"
        
    # 格式化成自然语言返回
    return f"{city}当前天气:{weather_desc}，气温{temp_c}摄氏度"