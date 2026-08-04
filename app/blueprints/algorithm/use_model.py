from openai import OpenAI
from datetime import datetime
import os

def analyze_schedule_results(solution, classroom_usage=None, time_usage=None, capacity_usage=None):
    client = OpenAI(
        api_key=os.environ["AI_API_KEY"],
        base_url=os.getenv("AI_BASE_URL", "https://api.siliconflow.cn/v1")
    )

    # 构建分析报告
    analysis_text = f"""你是一个专业的教学管理助手, 擅长分析教学数据并提供具体的优化建议。
我们学校本次排课结果的评估指标如下:

整体评分: {solution.fitness_score * 100:.1f}%

详细指标:
- 教师时间适应度: {solution.teacher_time_score * 100:.1f}%
- 班级时间适应度: {solution.class_time_score * 100:.1f}%
- 教室使用适应度: {solution.classroom_score * 100:.1f}%
- 资源利用率: {solution.resource_utilization_score * 100:.1f}%"""

    # 添加资源使用的详细指标（如果提供）
    if all(x is not None for x in [classroom_usage, time_usage, capacity_usage]):
        analysis_text += f"""

资源利用率详细指标:
- 教室使用率: {classroom_usage * 100:.1f}% (衡量教室资源分配效率)
- 时间利用率: {time_usage * 100:.1f}% (衡量可用时间段的使用效率)
- 容量利用率: {capacity_usage * 100:.1f}% (衡量教室容量与班级人数的匹配程度)"""

    # 添加分析请求
    analysis_text += """

请全面分析这次排课结果，对每个指标进行具体评价，指出存在的问题及其可能原因，并提供针对性的优化建议。
请从以下几个方面提供详细的建议:
1. 教师工作量分配的均衡性和合理性
2. 班级课程安排的科学性
3. 教室资源分配的效率
4. 整体资源利用的优化方向
5. 长期排课质量提升的策略"""

    messages = [
        {"role": "user", "content": analysis_text}
    ]

    response = client.chat.completions.create(
        model="ft:LoRA/Qwen/Qwen2.5-72B-Instruct:ntw6p7jpki:model:hbsexgierpdiocdbtnsx",
        messages=messages,
        stream=True,
        max_tokens=4096
    )

    # 收集AI的完整响应
    ai_analysis = ""
    for chunk in response:
        content = chunk.choices[0].delta.content
        ai_analysis += content if content else ""
        print(content, end='')

    return ai_analysis 
