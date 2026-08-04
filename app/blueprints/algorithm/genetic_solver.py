from datetime import datetime
import json
import os
import random
import numpy as np
from dataclasses import dataclass
from typing import List
import logging
from app.models import ScheduleTask, Classroom, Course, TeachingBuilding
from app.blueprints.algorithm.schedule_model import ScheduleModel
from flask import request, jsonify
from app.models import Class, Teacher, Classroom, ScheduleTask, SessionTaskAssociation, ScheduleResults, ScheduleTaskStatus
import pandas as pd
from .eva_model.model_loader import predict_schedule_quality
from ... import db
from app.blueprints.algorithm.use_model import analyze_schedule_results

# 定义遗传算法的基本参数
POPULATION_SIZE = 3  # 种群大小
MAX_GENERATIONS = 3  # 最大代数
MUTATION_RATE = 0.1    # 变异率
TOURNAMENT_SIZE = 5    # 锦标赛选择的个体数
CROSSOVER_RATE = 0.9   # 交叉率

@dataclass
class TimeSlot: 
    week: int
    day: int
    period: int

class GeneticScheduler:
    def __init__(self, session_id, population_size=3, mutation_rate=0.1, crossover_rate=0.9):
        self.session_id = session_id
        self.population_size = population_size
        self.mutation_rate = mutation_rate
        self.crossover_rate = crossover_rate

    def initialize_population(self, classes, rooms, week_range, tasks):
        """初始化种群"""
        try:
            population = []
            
            for i in range(self.population_size):
                # 使用不同的随机种子创建不同的排课方案
                seed = random.randint(1, 10000)
                print('\n使用种子生成排课方案:', seed)
                
                model = ScheduleModel(self.session_id, classes, rooms, week_range)
                model.create_schedule(tasks, seed)
                print('计算适应度分数')
                
                # 计算并打印该方案的各项分数
                try:
                    scores = model.calculate_fitness()
                    if not isinstance(scores, dict):
                        print(f"警告: 方案 {i+1} 的评分计算结果格式错误")
                        continue
                        
                    print("\n排课方案适应度分数:")
                    print("-" * 30)
                    print(f"教师时间匹配度: {scores.get('teacher_time_score', 0):.3f}")
                    print(f"班级时间匹配度: {scores.get('class_time_score', 0):.3f}")
                    print(f"教室匹配度: {scores.get('classroom_score', 0):.3f}")
                    print(f"资源利用率: {scores.get('resource_utilization_score', 0):.3f}")
                    print(f"总分: {scores.get('total_score', 0):.3f}")
                    print("-" * 30)
                except Exception as e:
                    print(f"计算方案 {i+1} 适应度分数时出错: {str(e)}")
                    continue
                
                population.append(model)
            
            return population
            
        except Exception as e:
            print(f"初始化种群时出错: {str(e)}")
            return []

    def evaluate_population(self, population):
        """评估种群中每个个体的适应度"""
        print('-'*50)
        print('评估种群适应度')
        try:
            for i, model in enumerate(population):
                try:
                    scores = model.calculate_fitness()
                    print(f"\n个体 {i+1} 评分:")
                    print(f"教师时间匹配度: {scores.get('teacher_time_score', 0):.3f}")
                    print(f"班级时间匹配度: {scores.get('class_time_score', 0):.3f}")
                    print(f"教室匹配度: {scores.get('classroom_score', 0):.3f}")
                    print(f"资源利用率: {scores.get('resource_utilization_score', 0):.3f}")
                    print(f"总分: {scores.get('total_score', 0):.3f}")
                except Exception as e:
                    print(f"计算个体 {i+1} 适应度时出错: {str(e)}")
                    continue
        except Exception as e:
            print(f"评估种群时出错: {str(e)}")

    def evolve_population(self, population):
        """进化种群 - 使用精英保留和锦标赛选择策略"""
        new_population = []
        
        # 计算每个个体的适应度得分
        fitness_scores = []
        for model in population:
            try:
                scores = model.calculate_fitness()
                if isinstance(scores, dict) and 'total_score' in scores:
                    fitness = scores['total_score']
                else:
                    # 如果没有总分，使用各项得分的加权平均
                    fitness = (
                        0.3 * scores.get('teacher_time_score', 0) + 
                        0.3 * scores.get('class_time_score', 0) + 
                        0.2 * scores.get('classroom_score', 0) + 
                        0.2 * scores.get('resource_utilization_score', 0)
                    )
                    
                # 存储适应度得分供后续使用
                model.fitness_score = fitness
                fitness_scores.append((model, fitness))
            except Exception as e:
                print(f"计算模型适应度时出错: {str(e)}")
                model.fitness_score = 0
                fitness_scores.append((model, 0))
        
        # 按适应度降序排序
        fitness_scores.sort(key=lambda x: x[1], reverse=True)
        
        # 应用精英保留策略 - 保留适应度最高的个体
        elite_count = max(1, int(self.population_size * 0.2))  # 保留20%的精英
        for i in range(min(elite_count, len(fitness_scores))):
            try:
                new_population.append(fitness_scores[i][0].clone())
                print(f"保留精英个体 {i+1}，适应度: {fitness_scores[i][1]:.3f}")
            except Exception as e:
                print(f"复制精英个体时出错: {str(e)}")
        
        # 生成其余个体
        remaining_slots = self.population_size - len(new_population)
        
        # 创建生成候选池 - 具有更高适应度的个体有更多机会被选中
        candidate_pool = []
        for model, fitness in fitness_scores:
            # 添加正比于适应度的数量的引用到候选池
            entries = max(1, int(fitness * 10))  # 至少有1个条目
            candidate_pool.extend([model] * entries)
                
        # 生成新一代
        for _ in range(remaining_slots):
            # 随机决定是使用交叉还是直接变异
            if random.random() < self.crossover_rate and len(population) >= 2:
                # 通过锦标赛选择两个父代
                parent1 = self._tournament_select(population)
                parent2 = self._tournament_select(population)
                
                # 交叉生成子代
                child = self._crossover(parent1, parent2)
                
                # 以一定概率进行变异
                if random.random() < self.mutation_rate:
                    self._mutate(child)
            else:
                # 直接选择一个个体并变异
                parent = random.choice(candidate_pool)
                child = parent.clone()
                self._mutate(child)
            
            # 添加到新种群
            new_population.append(child)
        
        # 确保种群大小正确
        if len(new_population) > self.population_size:
            new_population = new_population[:self.population_size]
        
        print(f"进化完成，新种群大小: {len(new_population)}")
        return new_population

    def _tournament_select(self, population, tournament_size=5):
        """锦标赛选择"""
        tournament = random.sample(population, tournament_size)
        return max(tournament, key=lambda x: x.fitness_score)

    def _crossover(self, parent1, parent2):
        """交叉操作 - 基于时间槽可用性检查的任务交换
        
        1. 随机选择要交换的任务
        2. 检查双方时间槽的可用性
        3. 如果可用则交换时间槽，并更新所有相关状态
        """
        # 创建两个子代（克隆父代）
        child1 = parent1.clone()
        child2 = parent2.clone()
        
        # 获取两个父代共有的任务
        common_tasks = set(parent1.task_assignment.keys()) & set(parent2.task_assignment.keys())
        if not common_tasks:
            print("没有可交换的共同任务")
            return child1  # 返回parent1的克隆
        
        # 随机选择20%-40%的任务进行交换尝试
        num_tasks = len(common_tasks)
        num_to_exchange = random.randint(max(1, int(num_tasks * 0.2)), max(2, int(num_tasks * 0.4)))
        tasks_to_try = random.sample(list(common_tasks), min(num_to_exchange, len(common_tasks)))
        
        print(f"尝试交换 {len(tasks_to_try)} 个任务的时间")
        
        for task_id in tasks_to_try:
            try:
                # 获取两个父代中该任务的时间槽和教室信息
                p1_data = parent1.task_assignment[task_id]
                p2_data = parent2.task_assignment[task_id]
                
                # 获取任务对象
                task = next((t for t in child1.tasks if str(t.task_id) == str(task_id)), None)
                if not task:
                    continue
                    
                # 检查双方的时间是否可以互换
                can_exchange = True
                
                # 检查parent2的时间是否适用于child1
                for slot in p2_data['time_slots']:
                    week_idx = slot.week - 1
                    day_idx = slot.day - 1
                    period_idx = slot.period - 1
                    
                    # 检查教师时间是否可用
                    if task.teacher_id in child1.teacher_index:
                        teacher_idx = child1.teacher_index[task.teacher_id]
                        if child1.teacher_matrix[teacher_idx, week_idx, day_idx, period_idx] != 0:
                            can_exchange = False
                            break
                    
                    # 检查班级时间是否可用
                    for class_id in task.class_composition.split(','):
                        if class_id in child1.class_index:
                            class_idx = child1.class_index[class_id]
                            if child1.class_matrix[class_idx, week_idx, day_idx, period_idx] != 0:
                                can_exchange = False
                                break
                    
                    # 检查教室时间是否可用
                    room_id = p2_data['room_id']
                    if room_id in child1.room_index:
                        room_idx = child1.room_index[room_id]
                        if child1.room_matrix[room_idx, week_idx, day_idx, period_idx] != 0:
                            can_exchange = False
                            break
                
                # 检查parent1的时间是否适用于child2
                if can_exchange:
                    for slot in p1_data['time_slots']:
                        week_idx = slot.week - 1
                        day_idx = slot.day - 1
                        period_idx = slot.period - 1
                        
                        # 检查教师时间是否可用
                        if task.teacher_id in child2.teacher_index:
                            teacher_idx = child2.teacher_index[task.teacher_id]
                            if child2.teacher_matrix[teacher_idx, week_idx, day_idx, period_idx] != 0:
                                can_exchange = False
                                break
                        
                        # 检查班级时间是否可用
                        for class_id in task.class_composition.split(','):
                            if class_id in child2.class_index:
                                class_idx = child2.class_index[class_id]
                                if child2.class_matrix[class_idx, week_idx, day_idx, period_idx] != 0:
                                    can_exchange = False
                                    break
                        
                        # 检查教室时间是否可用
                        room_id = p1_data['room_id']
                        if room_id in child2.room_index:
                            room_idx = child2.room_index[room_id]
                            if child2.room_matrix[room_idx, week_idx, day_idx, period_idx] != 0:
                                can_exchange = False
                                break
                
                # 如果可以交换，则执行交换操作
                if can_exchange:
                    print(f"交换任务 {task_id} 的时间")
                    
                    # 在child1中清除原时间槽的记录
                    old_slots1 = p1_data['time_slots']
                    old_room1 = p1_data['room_id']
                    for slot in old_slots1:
                        week_idx = slot.week - 1
                        day_idx = slot.day - 1
                        period_idx = slot.period - 1
                        
                        # 清除教师矩阵
                        if task.teacher_id in child1.teacher_index:
                            teacher_idx = child1.teacher_index[task.teacher_id]
                            child1.teacher_matrix[teacher_idx, week_idx, day_idx, period_idx] = 0
                        
                        # 清除班级矩阵
                        for class_id in task.class_composition.split(','):
                            if class_id in child1.class_index:
                                class_idx = child1.class_index[class_id]
                                child1.class_matrix[class_idx, week_idx, day_idx, period_idx] = 0
                        
                        # 清除教室矩阵
                        if old_room1 in child1.room_index:
                            room_idx = child1.room_index[old_room1]
                            child1.room_matrix[room_idx, week_idx, day_idx, period_idx] = 0
                        
                        # 清除occupied_slots
                        if task.teacher_id in child1.occupied_slots['teacher']:
                            child1.occupied_slots['teacher'][task.teacher_id].discard(slot)
                        for class_id in task.class_composition.split(','):
                            if class_id in child1.occupied_slots['class']:
                                child1.occupied_slots['class'][class_id].discard(slot)
                        if old_room1 in child1.occupied_slots['room']:
                            child1.occupied_slots['room'][old_room1].discard(slot)
                    
                    # 在child1中添加新时间槽的记录
                    new_slots1 = p2_data['time_slots']
                    new_room1 = p2_data['room_id']
                    for slot in new_slots1:
                        week_idx = slot.week - 1
                        day_idx = slot.day - 1
                        period_idx = slot.period - 1
                        
                        # 更新教师矩阵
                        if task.teacher_id in child1.teacher_index:
                            teacher_idx = child1.teacher_index[task.teacher_id]
                            child1.teacher_matrix[teacher_idx, week_idx, day_idx, period_idx] = task_id
                        
                        # 更新班级矩阵
                        for class_id in task.class_composition.split(','):
                            if class_id in child1.class_index:
                                class_idx = child1.class_index[class_id]
                                child1.class_matrix[class_idx, week_idx, day_idx, period_idx] = task_id
                        
                        # 更新教室矩阵
                        if new_room1 in child1.room_index:
                            room_idx = child1.room_index[new_room1]
                            child1.room_matrix[room_idx, week_idx, day_idx, period_idx] = task_id
                        
                        # 更新occupied_slots
                        if task.teacher_id in child1.occupied_slots['teacher']:
                            child1.occupied_slots['teacher'][task.teacher_id].add(slot)
                        for class_id in task.class_composition.split(','):
                            if class_id in child1.occupied_slots['class']:
                                child1.occupied_slots['class'][class_id].add(slot)
                        if new_room1 in child1.occupied_slots['room']:
                            child1.occupied_slots['room'][new_room1].add(slot)
                    
                    # 更新task_assignment
                    child1.task_assignment[task_id] = p2_data.copy()
                    
                    print(f"成功交换任务 {task_id} 的时间")
                    
            except Exception as e:
                print(f"交换任务 {task_id} 时出错: {str(e)}")
                continue
        
        return child1

    def _mutate(self, model):
        """变异操作 - 实现两种变异策略
        
        1. 完全重排：重新初始化并排所有任务
        2. 部分重排：随机选择一些任务清除并重新排课
        """
        # 确保有任务可以变异
        if not model.task_assignment:
            print("警告: 没有任务可以变异")
            return
            
        # 随机选择变异类型
        mutation_type = random.choice(['full_reschedule', 'partial_reschedule'])
        
        try:
            if mutation_type == 'full_reschedule':
                print("执行完全重排变异")
                # 清除所有排课记录
                model.class_matrix.fill(0)  # 清空班级排课矩阵
                model.teacher_matrix.fill(0)  # 清空教师排课矩阵
                model.room_matrix.fill(0)  # 清空教室排课矩阵
                
                # 重置已占用时间槽
                model.occupied_slots = {
                    'class': {class_id: set() for class_id in model.class_index},
                    'teacher': {teacher_id: set() for teacher_id in model.teacher_index},
                    'room': {room.classroom_name: set() for room in model.rooms}
                }
                model.task_assignment.clear()  # 清空任务分配记录
                model.task_results.clear()  # 清空任务结果
                
                # 重新排课
                seed = random.randint(1, 10000)
                model.create_schedule(model.tasks, seed)
                
            else:  # partial_reschedule
                # 随机选择20%-40%的任务进行重排
                num_tasks = len(model.task_assignment)
                num_to_reschedule = random.randint(max(1, int(num_tasks * 0.2)), max(2, int(num_tasks * 0.4)))
                selected_task_ids = random.sample(list(model.task_assignment.keys()), num_to_reschedule)
                
                print(f"执行部分重排变异，选择了 {num_to_reschedule} 个任务")
                
                # 清除选中任务的排课记录
                for task_id in selected_task_ids:
                    # 获取任务对象
                    task = next((t for t in model.tasks if str(t.task_id) == str(task_id)), None)
                    if not task:
                        continue
                        
                    # 从时间矩阵和占用记录中移除任务
                    if task_id in model.task_assignment:
                        task_result = model.task_assignment[task_id]
                        if 'time_slots' in task_result and 'room_id' in task_result:
                            time_slots = task_result['time_slots']
                            room_id = task_result['room_id']
                            
                            # 清除每个时间槽的占用记录
                            for slot in time_slots:
                                week_idx = slot.week - 1
                                day_idx = slot.day - 1
                                period_idx = slot.period - 1
                                
                                # 清除教师矩阵中的记录
                                if task.teacher_id in model.teacher_index:
                                    teacher_idx = model.teacher_index[task.teacher_id]
                                    model.teacher_matrix[teacher_idx, week_idx, day_idx, period_idx] = 0
                                
                                # 清除班级矩阵中的记录
                                for class_id in task.class_composition.split(','):
                                    if class_id in model.class_index:
                                        class_idx = model.class_index[class_id]
                                        model.class_matrix[class_idx, week_idx, day_idx, period_idx] = 0
                                
                                # 清除教室矩阵中的记录
                                if room_id in model.room_index:
                                    room_idx = model.room_index[room_id]
                                    model.room_matrix[room_idx, week_idx, day_idx, period_idx] = 0
                                
                                # 清除occupied_slots中的记录
                                if task.teacher_id in model.occupied_slots['teacher']:
                                    model.occupied_slots['teacher'][task.teacher_id].discard(slot)
                                
                                for class_id in task.class_composition.split(','):
                                    if class_id in model.occupied_slots['class']:
                                        model.occupied_slots['class'][class_id].discard(slot)
                                
                                if room_id in model.occupied_slots['room']:
                                    model.occupied_slots['room'][room_id].discard(slot)
                    
                    # 从任务分配记录中移除
                    model.task_assignment.pop(task_id, None)
                    model.task_results.pop(task_id, None)
                
                # 重新排课
                for task_id in selected_task_ids:
                    task = next((t for t in model.tasks if str(t.task_id) == str(task_id)), None)
                    if task:
                        seed = random.randint(1, 10000)
                        model._assign_task(task, seed)
        
        except Exception as e:
            print(f"变异操作出错: {str(e)}")
            import traceback
            traceback.print_exc()

    def _repair_schedule(self, model):
        """修复排课方案中的冲突
        
        检查并解决时间冲突、教室冲突等问题
        """
        try:
            # 1. 检查班级时间冲突
            class_conflicts = self._check_class_conflicts(model)
            
            # 2. 检查教师时间冲突
            teacher_conflicts = self._check_teacher_conflicts(model)
            
            # 3. 检查教室时间冲突
            room_conflicts = self._check_room_conflicts(model)
            
            # 合并所有冲突
            all_conflicts = class_conflicts + teacher_conflicts + room_conflicts
            
            if all_conflicts:
                print(f"发现 {len(all_conflicts)} 个冲突，尝试修复...")
                
                # 对每个冲突进行修复
                for conflict in all_conflicts:
                    task_id = conflict['task_id']
                    task = next((t for t in model.tasks if str(t.task_id) == str(task_id)), None)
                    
                    if task:
                        # 从时间矩阵中移除该任务
                        self._remove_task_from_schedule(model, task_id)
                        
                        # 重新安排该任务
                        model._assign_task(task, random.randint(1, 10000))
            
            return True
            
        except Exception as e:
            print(f"修复排课方案时出错: {str(e)}")
            return False
    
    def _remove_task_from_schedule(self, model, task_id):
        """从排课矩阵中移除任务"""
        try:
            task_result = model.task_assignment.get(str(task_id))
            if task_result and 'time_slots' in task_result and 'room_id' in task_result:
                # 获取时间槽和教室
                time_slots = task_result['time_slots']
                room_id = task_result['room_id']
                
                # 调用模型的方法来标记这些槽为未占用
                for slot in time_slots:
                    if hasattr(model, '_mark_slot_as_unoccupied'):
                        model._mark_slot_as_unoccupied(slot, room_id)
                
                # 从任务分配中移除
                model.task_assignment.pop(str(task_id), None)
                
                # 从任务结果中移除
                if task_id in model.task_results:
                    model.task_results.pop(task_id, None)
                
                return True
                
        except Exception as e:
            print(f"从排课矩阵中移除任务 {task_id} 时出错: {str(e)}")
        
        return False
    
    def _check_class_conflicts(self, model):
        """检查班级时间冲突"""
        conflicts = []
        
        try:
            # 获取所有班级的占用情况
            class_occupied_slots = {}
            
            # 遍历所有任务
            for task_id, task_result in model.task_assignment.items():
                if 'time_slots' not in task_result:
                    continue
                
                task = next((t for t in model.tasks if str(t.task_id) == str(task_id)), None)
                if not task or not task.class_composition:
                    continue
                
                # 获取任务相关的班级
                class_ids = [c.strip() for c in task.class_composition.split(',')]
                
                # 检查每个时间槽
                for slot in task_result['time_slots']:
                    slot_key = (getattr(slot, 'week', 0), getattr(slot, 'day', 0), getattr(slot, 'period', 0))
                    
                    # 检查每个班级
                    for class_id in class_ids:
                        if class_id not in class_occupied_slots:
                            class_occupied_slots[class_id] = {}
                        
                        # 检查冲突
                        if slot_key in class_occupied_slots[class_id]:
                            # 发现冲突
                            conflicts.append({
                                'type': 'class',
                                'class_id': class_id,
                                'task_id': task_id,
                                'slot': slot_key,
                                'existing_task': class_occupied_slots[class_id][slot_key]
                            })
                        else:
                            # 标记为占用
                            class_occupied_slots[class_id][slot_key] = task_id
            
        except Exception as e:
            print(f"检查班级冲突时出错: {str(e)}")
        
        return conflicts
    
    def _check_teacher_conflicts(self, model):
        """检查教师时间冲突"""
        conflicts = []
        
        try:
            # 获取所有教师的占用情况
            teacher_occupied_slots = {}
            
            # 遍历所有任务
            for task_id, task_result in model.task_assignment.items():
                if 'time_slots' not in task_result:
                    continue
                
                task = next((t for t in model.tasks if str(t.task_id) == str(task_id)), None)
                if not task or not task.teacher_id:
                    continue
                
                teacher_id = task.teacher_id
                
                # 检查每个时间槽
                for slot in task_result['time_slots']:
                    slot_key = (getattr(slot, 'week', 0), getattr(slot, 'day', 0), getattr(slot, 'period', 0))
                    
                    if teacher_id not in teacher_occupied_slots:
                        teacher_occupied_slots[teacher_id] = {}
                    
                    # 检查冲突
                    if slot_key in teacher_occupied_slots[teacher_id]:
                        # 发现冲突
                        conflicts.append({
                            'type': 'teacher',
                            'teacher_id': teacher_id,
                            'task_id': task_id,
                            'slot': slot_key,
                            'existing_task': teacher_occupied_slots[teacher_id][slot_key]
                        })
                    else:
                        # 标记为占用
                        teacher_occupied_slots[teacher_id][slot_key] = task_id
            
        except Exception as e:
            print(f"检查教师冲突时出错: {str(e)}")
        
        return conflicts
    
    def _check_room_conflicts(self, model):
        """检查教室时间冲突"""
        conflicts = []
        
        try:
            # 获取所有教室的占用情况
            room_occupied_slots = {}
            
            # 遍历所有任务
            for task_id, task_result in model.task_assignment.items():
                if 'time_slots' not in task_result or 'room_id' not in task_result:
                    continue
                
                room_id = task_result['room_id']
                
                # 检查每个时间槽
                for slot in task_result['time_slots']:
                    slot_key = (getattr(slot, 'week', 0), getattr(slot, 'day', 0), getattr(slot, 'period', 0))
                    
                    if room_id not in room_occupied_slots:
                        room_occupied_slots[room_id] = {}
                    
                    # 检查冲突
                    if slot_key in room_occupied_slots[room_id]:
                        # 发现冲突
                        conflicts.append({
                            'type': 'room',
                            'room_id': room_id,
                            'task_id': task_id,
                            'slot': slot_key,
                            'existing_task': room_occupied_slots[room_id][slot_key]
                        })
                    else:
                        # 标记为占用
                        room_occupied_slots[room_id][slot_key] = task_id
            
        except Exception as e:
            print(f"检查教室冲突时出错: {str(e)}")
        
        return conflicts

    def solve(self, classes, rooms, week_range, tasks, max_generations=MAX_GENERATIONS):
        """执行遗传算法求解排课问题"""
        task_status = None
        try:
            # 清除当前会话的旧状态记录
            try:
                from app.models import ScheduleTaskStatus
                from app.extensions import db
                
                # 确保session_id不为空
                if not self.session_id:
                    raise ValueError("session_id cannot be null")
                
                print("\n清理旧的任务状态记录...")
                # 先提交任何未完成的事务
                db.session.commit()
                
                # 删除旧记录
                ScheduleTaskStatus.query.filter_by(session_id=self.session_id).delete()
                db.session.commit()
                print("已清理旧的任务状态记录")
                
                # 开始新的事务
                db.session.begin_nested()
                
                # 创建新的任务状态记录
                task_status = ScheduleTaskStatus(
                    session_id=self.session_id,
                    status='running',
                    current_stage='初始化',
                    total_tasks=len(tasks) * self.population_size,
                    completed_tasks=0
                )
                db.session.add(task_status)
                db.session.commit()
                print("已创建新的任务状态记录")
                
            except Exception as e:
                print(f"初始化任务状态记录时出错: {str(e)}")
                db.session.rollback()
                # 如果是事务相关错误，尝试重新开始事务
                try:
                    db.session.rollback()
                    # 重新创建状态记录
                    task_status = ScheduleTaskStatus(
                        session_id=self.session_id,
                        status='running',
                        current_stage='初始化',
                        total_tasks=len(tasks) * self.population_size,
                        completed_tasks=0
                    )
                    db.session.add(task_status)
                    db.session.commit()
                except Exception as inner_e:
                    print(f"重试创建任务状态记录时出错: {str(inner_e)}")
                    import traceback
                    traceback.print_exc()
            
            print("\n" + "="*50)
            print("配置信息:")
            print("="*50)
            print(f"- 周次范围: {week_range[0]}-{week_range[1]} (共{week_range[1]-week_range[0]+1}周)")
            print(f"- 每周天数: 7 (周一至周日)")
            print(f"- 每天节数: 8")
            print(f"- 班级数量: {len(classes)}")
            print(f"- 教室数量: {len(rooms)}")
            print(f"- 任务数量: {len(tasks)}")
            print(f"- 种群大小: {self.population_size}")
            print(f"- 最大代数: {max_generations}")
            print(f"- 变异率: {self.mutation_rate}")
            print(f"- 交叉率: {self.crossover_rate}")
        
            # 初始化种群
            print('开始初始化种群')
            # 更新状态为排课中
            if task_status:
                task_status.current_stage = 'scheduling'
                db.session.commit()
                print("已更新状态为排课中")
            
            population = self.initialize_population(classes, rooms, week_range, tasks)
            
            # 记录每代的最佳得分
            best_scores = []
            best_solution = None
            best_predicted_score = 0
            best_scores_data = None
            
            # 遗传算法主循环 - 代际迭代进化
            print("\n" + "="*50)
            print("开始遗传算法迭代...")
            
            # 更新状态为优化中
            if task_status:
                task_status.current_stage = 'optimizing'
                db.session.commit()
                print("已更新状态为优化中")
            
            for generation in range(max_generations):
                print(f"\n第 {generation + 1}/{max_generations} 代")
                
                # 评估当前种群
                print("评估当前种群...")
                solutions_with_scores = []
                
                for i, solution in enumerate(population):
                    try:
                        # 计算适应度
                        scores = solution.calculate_fitness()
                        if not isinstance(scores, dict):
                            print(f"警告: 解决方案 {i+1} 的评分计算结果格式错误")
                            continue
                            
                        # 转换评分为浮点数并创建输入字典
                        model_input = {
                            "teacher_time_score": float(scores.get('teacher_time_score', 0)),
                            "class_time_score": float(scores.get('class_time_score', 0)),
                            "classroom_score": float(scores.get('classroom_score', 0)),
                            "resource_score": float(scores.get('resource_utilization_score', 0))
                        }
                        
                        # 使用模型预测方案质量
                        predicted_score = predict_schedule_quality(model_input)
                        
                        # 存储得分信息
                        solutions_with_scores.append({
                            'solution': solution,
                            'predicted_score': float(predicted_score) if predicted_score is not None else 0,
                            'scores': scores
                        })
                        
                        # 更新解决方案的fitness_score属性，供进化过程使用
                        solution.fitness_score = float(predicted_score) if predicted_score is not None else 0
                        
                    except Exception as e:
                        print(f"评估解决方案 {i+1} 时出错: {str(e)}")
                        continue
                
                # 检查是否有有效解决方案
                if not solutions_with_scores:
                    print("未找到有效的排课方案，尝试重新初始化种群")
                    population = self.initialize_population(classes, rooms, week_range, tasks)
                    continue
                
                # 获取当前代的最佳解决方案
                current_best = max(solutions_with_scores, key=lambda x: x['predicted_score'])
                current_best_score = current_best['predicted_score']
                
                # 更新全局最佳解决方案
                if best_solution is None or current_best_score > best_predicted_score:
                    best_solution = current_best['solution']
                    best_predicted_score = current_best_score
                    best_scores_data = current_best['scores']
                    print(f"发现新的最佳解决方案，得分: {best_predicted_score:.4f}")
                
                # 记录当前代的最佳得分
                best_scores.append(current_best_score)
                
                # 打印当前代情况
                print(f"当前代最佳得分: {current_best_score:.4f}")
                print(f"历史最佳得分: {best_predicted_score:.4f}")
                
                # 如果最佳得分达到阈值，提前结束迭代
                if best_predicted_score >= 0.85:
                    print(f"最佳得分 {best_predicted_score:.4f} 已达到阈值 0.85，提前结束迭代")
                    break
                
                # 如果不是最后一代，继续进化
                if generation < max_generations - 1:
                    # 进化种群
                    print("进化种群...")
                    try:
                        # 使用我们优化的进化方法
                        population = self.evolve_population(population)
                        print(f"种群进化完成，新种群大小: {len(population)}")
                    except Exception as e:
                        print(f"种群进化过程出错: {str(e)}")
                        import traceback
                        traceback.print_exc()
            
            print("\n" + "="*50)
            print("遗传算法迭代完成")
            print(f"总代数: {len(best_scores)}")
            print(f"最终最佳得分: {best_predicted_score:.4f}")
            
            # 更新状态为评估中
            if task_status:
                task_status.current_stage = 'evaluating'
                db.session.commit()
                print("已更新状态为评估中")
            
            # 使用最佳解决方案
            solution = best_solution
            scores = best_scores_data
            predicted_score = best_predicted_score
        
            print("\n选择的最佳方案:")
            print(f"模型预测得分: {predicted_score:.3f}")
            print(f"详细评分:")
            print(f"- 教师时间匹配度: {float(scores.get('teacher_time_score', 0)):.3f}")
            print(f"- 班级时间匹配度: {float(scores.get('class_time_score', 0)):.3f}")
            print(f"- 教室匹配度: {float(scores.get('classroom_score', 0)):.3f}")
            print(f"- 资源利用率: {float(scores.get('resource_utilization_score', 0)):.3f}")
            
            # 生成排课结果字典
            scheduling_results = {
                "meta_info": {
                    "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    "week_range": f"week{week_range[0]}-{week_range[1]}",
                    "fitness_score": float(predicted_score),
                    "generations": len(best_scores),
                    "best_scores_history": [float(score) for score in best_scores]
                },
                "teaching_tasks": {}
            }
        
            # 从solution.task_results获取排课结果
            for task_id, result in solution.task_results.items():
                try:
                    task = next((t for t in tasks if str(t.task_id) == str(task_id)), None)
                    if not task:
                        print(f"警告: 未找到任务 {task_id}")
                        continue
                    
                    # 检查result是否为列表
                    if isinstance(result, list):
                        # 直接处理列表中的每个元素
                        for slot_data in result:
                            try:
                                # 确保课程ID是整数
                                try:
                                    # 获取slot_data中的course_id
                                    if "course_id" in slot_data:
                                        course_id = slot_data["course_id"]
                                    else:
                                        # 如果没有，则从数据库查询
                                        course = Course.query.filter_by(course_code=task.course_code).first()
                                        course_id = course.course_id if course else 0
                                        print(f"警告: 使用数据库查询获取course_id: {course_id}")
                                except Exception as e:
                                    print(f"获取course_id出错: {str(e)}")
                                    course = Course.query.filter_by(course_code=task.course_code).first()
                                    course_id = course.course_id if course else 0
                                
                                # 确保其他字段存在
                                if all(key in slot_data for key in ["task_id", "course_name", "teacher_id", "continuous_periods",
                                                               "continuous_period_index", "course_order", "total_course_count",
                                                               "class_composition", "week", "day", "period", "campus",
                                                               "building_id", "classroom_id", "is_scheduled", "status"]):
                                    
                                    # 直接将列表中的数据添加到scheduling_results
                                    scheduling_results["teaching_tasks"].setdefault(task_id, []).append(slot_data)
                                else:
                                    print(f"警告: 时间槽数据缺少必要字段: {slot_data.keys()}")
                            except Exception as e:
                                print(f"处理时间槽数据出错: {str(e)}")
                                continue
                    
                    else:
                        print(f"警告: 任务 {task_id} 的结果不是列表格式，而是 {type(result)}")
                        continue
                            
                except Exception as e:
                    print(f"处理任务 {task_id} 结果时出错: {str(e)}")
                    continue
            
            # 保存结果到数据库
            print("\n保存结果到数据库...")
            solution.save_schedule_results(scheduling_results)
            print("排课结果保存成功")
            
            # 生成评价结果并保存
            print("\n生成排课评价结果...")
            
            # 计算详细的资源利用率指标
            classroom_usage = solution.calculate_classroom_fitness()
            time_usage = solution._calculate_time_usage()
            capacity_usage = solution._calculate_classroom_usage()
            
            # 使用AI大模型生成分析结果
            print("\n调用AI大模型生成评价结果...")
            
            # 为了便于传递完整评分数据，创建一个包含所有必要属性的类
            class ScoreContainer:
                def __init__(self, fitness_score, teacher_time_score, class_time_score, 
                           classroom_score, resource_utilization_score):
                    self.fitness_score = fitness_score
                    self.teacher_time_score = teacher_time_score
                    self.class_time_score = class_time_score
                    self.classroom_score = classroom_score
                    self.resource_utilization_score = resource_utilization_score
            
            # 创建评分容器
            score_container = ScoreContainer(
                fitness_score=float(predicted_score),
                teacher_time_score=float(scores.get('teacher_time_score', 0)),
                class_time_score=float(scores.get('class_time_score', 0)),
                classroom_score=float(scores.get('classroom_score', 0)),
                resource_utilization_score=float(scores.get('resource_utilization_score', 0))
            )
            
            # 调用AI分析
            try:
                ai_analysis = analyze_schedule_results(
                    score_container,
                    classroom_usage=float(classroom_usage),
                    time_usage=float(time_usage),
                    capacity_usage=float(capacity_usage)
                )
                print("AI评价生成成功")
            except Exception as e:
                print(f"调用AI大模型生成评价失败: {str(e)}")
                # 失败时使用备用的模板方法
                print("使用备用模板方法生成评价...")
                ai_analysis = f"""基于学校本次排课结果评估指标分析，我提供以下优化建议：

1. 整体评分({predicted_score*100:.1f}%)表现{'优秀' if predicted_score >= 0.9 else '良好' if predicted_score >= 0.8 else '一般'}：
   - 各项指标{'均处于优秀水平' if predicted_score >= 0.9 else '表现良好' if predicted_score >= 0.8 else '有待提升'}
   - {'寻找维持高水平的方法和机制，确保长期稳定' if predicted_score >= 0.9 else '需要进一步优化和改进' if predicted_score >= 0.8 else '建议重点关注薄弱环节'}
   - {'建立指标监控系统，防止出现任何下滑' if predicted_score >= 0.9 else '定期评估和优化' if predicted_score >= 0.8 else '制定具体改进计划'}

2. 教师时间适应度({scores['teacher_time_score']*100:.1f}%)：
   - {'时间安排合理，教师工作负载均衡' if scores['teacher_time_score'] >= 0.9 else '时间分配基本合理，仍有优化空间' if scores['teacher_time_score'] >= 0.8 else '教师时间安排需要调整'}
   - {'建议保持当前的排课策略' if scores['teacher_time_score'] >= 0.9 else '可以适当调整教师工作量分布' if scores['teacher_time_score'] >= 0.8 else '需要重新规划教师时间分配'}

3. 班级时间适应度({scores['class_time_score']*100:.1f}%)：
   - {'课程安排科学，有利于学生学习' if scores['class_time_score'] >= 0.9 else '课程分布基本合理' if scores['class_time_score'] >= 0.8 else '班级课程安排需要优化'}
   - {'继续维持当前的课程分布方式' if scores['class_time_score'] >= 0.9 else '可以微调课程间隔和连续性' if scores['class_time_score'] >= 0.8 else '建议重新安排课程时间分布'}

4. 教室匹配度({scores['classroom_score']*100:.1f}%)：
   - {'教室资源分配高效合理' if scores['classroom_score'] >= 0.9 else '教室使用基本合理' if scores['classroom_score'] >= 0.8 else '教室分配效率有待提高'}
   - {'保持当前的教室分配策略' if scores['classroom_score'] >= 0.9 else '可以优化特殊教室的使用' if scores['classroom_score'] >= 0.8 else '需要重新规划教室分配方案'}

5. 资源利用率({scores['resource_utilization_score']*100:.1f}%)：
   - 教室使用率: {classroom_usage*100:.1f}%
   - 时间利用率: {time_usage*100:.1f}%
   - 容量利用率: {capacity_usage*100:.1f}%
   - {'资源利用效率极高' if scores['resource_utilization_score'] >= 0.9 else '资源利用基本合理' if scores['resource_utilization_score'] >= 0.8 else '资源利用效率需要提升'}

6. 遗传算法收敛情况:
   - 运行代数: {len(best_scores)}代
   - 起始得分: {best_scores[0] if best_scores else 0:.3f}
   - 最终得分: {best_predicted_score:.3f}
   - 提升幅度: {(best_predicted_score - best_scores[0])*100 if best_scores else 0:.1f}%

建议：
1. {'维持当前的优秀排课水平，建立长效机制' if predicted_score >= 0.9 
   else '针对性优化各项指标，提升整体水平' if predicted_score >= 0.8 
   else '全面审视排课方案，重点改进薄弱环节'}
2. {'定期评估和监控，确保持续优化' if predicted_score >= 0.9 
   else '关注教师和学生反馈，持续改进' if predicted_score >= 0.8 
   else '建立详细的改进计划和时间表'}
3. {'探索更多创新优化方案' if predicted_score >= 0.9 
   else '寻找更多优化空间' if predicted_score >= 0.8 
   else '可以考虑重新制定排课策略'}"""

            # 创建并保存评估结果
            from app.models import FitnessResults
            
            try:
                from app.extensions import db
                
                # 删除同一session的旧评估结果
                print("\n清理旧的评估结果...")
                old_results = FitnessResults.query.filter_by(session_id=self.session_id).all()
                if old_results:
                    for result in old_results:
                        db.session.delete(result)
                    db.session.commit()
                    print(f"已删除 {len(old_results)} 条旧的评估结果")
                
                # 创建新的评估结果
                fitness_result = FitnessResults(
                    session_id=self.session_id,
                    teacher_time_fitness=float(scores['teacher_time_score']),
                    class_time_fitness=float(scores['class_time_score']),
                    classroom_fitness=float(scores['classroom_score']),
                    resource_utilization=float(scores['resource_utilization_score']),
                    classroom_usage=float(classroom_usage),
                    capacity_usage=float(capacity_usage),
                    time_usage=float(time_usage),
                    total_fitness=float(predicted_score),
                    ai_analysis_result=ai_analysis
                )
                
                # 保存新的评估结果
                db.session.add(fitness_result)
                db.session.commit()
                print("新的评价结果保存成功")
            except Exception as e:
                print(f"保存评价结果时出错: {str(e)}")
                db.session.rollback()
            
            # 打印评价结果
            print("\n================ 排课评价结果 ================")
            print(f"总体评分: {predicted_score*100:.1f}%")
            print(f"教师时间匹配度: {scores['teacher_time_score']*100:.1f}%")
            print(f"班级时间匹配度: {scores['class_time_score']*100:.1f}%")
            print(f"教室匹配度: {scores['classroom_score']*100:.1f}%")
            print(f"资源利用率: {scores['resource_utilization_score']*100:.1f}%")
            print("\n详细资源利用指标:")
            print(f"- 教室使用率: {classroom_usage*100:.1f}%")
            print(f"- 时间利用率: {time_usage*100:.1f}%")
            print(f"- 容量利用率: {capacity_usage*100:.1f}%")
            print("\n遗传算法迭代情况:")
            print(f"- 总代数: {len(best_scores)}")
            if best_scores:
                print(f"- 初始得分: {best_scores[0]:.4f}")
                print(f"- 最终得分: {best_predicted_score:.4f}")
                print(f"- 提升比例: {(best_predicted_score - best_scores[0])/best_scores[0]*100:.1f}%")
            print("\nAI分析建议已保存到数据库")
            print("============================================")
        
            # 更新任务状态为已完成
            if task_status:
                try:
                    task_status.status = 'completed'
                    task_status.completed_at = datetime.now()
                    db.session.commit()
                    print("已更新任务状态为已完成")
                except Exception as e:
                    print(f"更新任务完成状态时出错: {str(e)}")
                    try:
                        db.session.rollback()
                    except:
                        pass
        
            return {
                "results": scheduling_results,
                "predicted_score": predicted_score,
                "fitness_scores": scores,
                "resource_usage": {
                    "classroom_usage": classroom_usage,
                    "time_usage": time_usage,
                    "capacity_usage": capacity_usage
                },
                "solution": solution,
                "best_scores_history": best_scores
            }
            
        except Exception as e:
            # 如果发生错误，将状态更新为error
            if task_status:
                try:
                    task_status.status = 'error'
                    task_status.completed_at = datetime.now()
                    db.session.commit()
                    print("已更新任务状态为错误")
                except Exception as inner_e:
                    print(f"更新任务错误状态时出错: {str(inner_e)}")
                    try:
                        db.session.rollback()
                    except:
                        pass
            
            print(f"遗传算法求解过程出错: {str(e)}")
            import traceback
            traceback.print_exc()
            return None

def run_genetic_schedule(session_id=1):
    print("run_genetic_schedule")
    try:
        # 将 session_id 默认设置为 1
        session_id = 1
        # 尝试获取 JSON 数据，如果没有则使用默认值
        data = request.get_json(silent=True) or {}
        week_range = data.get('week_range', (1, 18))
        population_size = data.get('population_size', POPULATION_SIZE)
        max_generations = data.get('max_generations', MAX_GENERATIONS)
        
        # 在指定 session 下获取所需数据
        tasks = ScheduleTask.query.join(SessionTaskAssociation).filter(
            SessionTaskAssociation.session_id == session_id
        ).all()
        
        if not tasks:
            return jsonify({
                "status": "error",
                "message": "该排课会话下没有待排课任务"
            }), 400
        else:
            for task in tasks:
                print(f"taskID: {task.task_id}, Course name: {task.course_name}, Teacher ID: {task.teacher_id}, Class composition: {task.class_composition}")
        
        # 获取相关的班级、教室和教师
        class_ids = set()
        for task in tasks:
            if task.class_composition:  # 只处理非空的class_composition
                class_ids.update(task.class_composition.split(','))
            else:
                print(f"Skipping task {task.task_id} with empty class composition")

        print(f"Collected class_ids: {class_ids}")
        classes = Class.query.filter(Class.class_name.in_(class_ids)).all() if class_ids else []  # 如果class_ids为空，返回空列表
        rooms = Classroom.query.all()
        
        # 初始化遗传算法调度器
        scheduler = GeneticScheduler(
            session_id=session_id,
            population_size=population_size,
            mutation_rate=0.1,
            crossover_rate=0.9
        )
        print('Successfully initialized scheduler')
        
        # 运行遗传算法
        result = scheduler.solve(
            classes=classes,
            rooms=rooms,
            week_range=week_range,
            tasks=tasks,
            max_generations=max_generations
        )
        
        if result:
            # 调试打印结果结构
            print("\n============ 排课结果详细结构 ============")
            print(f"结果类型: {type(result)}")
            print(f"结果顶层键: {list(result.keys())}")
            
            # 打印meta_info结构
            if "results" in result and isinstance(result["results"], dict) and "meta_info" in result["results"]:
                meta_info = result["results"]["meta_info"]
                print("\n【meta_info】结构:")
                print(f"类型: {type(meta_info)}")
                print(f"键: {list(meta_info.keys())}")
                print(f"内容: {meta_info}")
            
            # 打印fitness_scores等结构信息
            if "fitness_scores" in result:
                fitness_scores = result["fitness_scores"]
                print("\n【fitness_scores】结构:")
                print(f"类型: {type(fitness_scores)}")
                if isinstance(fitness_scores, dict):
                    print(f"键: {list(fitness_scores.keys())}")
                    print(f"内容: {fitness_scores}")
            
            # 打印resource_usage结构
            if "resource_usage" in result:
                resource_usage = result["resource_usage"]
                print("\n【resource_usage】结构:")
                print(f"类型: {type(resource_usage)}")
                if isinstance(resource_usage, dict):
                    print(f"键: {list(resource_usage.keys())}")
                    print(f"内容: {resource_usage}")
            
            # 打印predicted_score
            if "predicted_score" in result:
                print(f"\n【predicted_score】: {result['predicted_score']}")
            
            print("============================================\n")
            
            # 从result中获取排课结果
            scheduling_results = result.get("results", {})
            predicted_score = result.get("predicted_score", 0)
            fitness_scores = result.get("fitness_scores", {})
            resource_usage = result.get("resource_usage", {})
            
            try:
                # 获取排课模型中的task_results
                solution = result.get("solution")
                if solution and hasattr(solution, 'task_results'):
                    task_results = solution.task_results
                    print(f"\n从排课模型中获取到 {len(task_results)} 个任务的结果")
                    
                    # 先删除同一session的旧排课结果
                    old_schedule_results = ScheduleResults.query.filter_by(session_id=session_id).all()
                    if old_schedule_results:
                        for old_result in old_schedule_results:
                            db.session.delete(old_result)
                        db.session.commit()
                        print(f"已删除 {len(old_schedule_results)} 条旧的排课结果")
                    
                    # 直接保存准备好的数据到数据库
                    success_count = 0
                    skipped_count = 0
                    
                    for task_id, formatted_slots in task_results.items():
                        if not formatted_slots:
                            print(f"任务 {task_id} 没有排课结果")
                            skipped_count += 1
                            continue
                            
                        print(f"任务 {task_id} 有 {len(formatted_slots)} 个时间槽")
                        
                        # 保存每个时间槽数据
                        saved_count = 0
                        for slot_data in formatted_slots:
                            try:
                                # 确保slot_data是字典且包含所有必要字段
                                if isinstance(slot_data, dict) and all(key in slot_data for key in [
                                    "session_id", "task_id", "course_id", "course_name", "teacher_id",
                                    "continuous_periods", "continuous_period_index", "course_order",
                                    "total_course_count", "class_composition", "week", "day", "period",
                                    "campus", "building_id", "classroom_id", "is_scheduled", "status"
                                ]):
                                    schedule_result = ScheduleResults(
                                        session_id=session_id,
                                        task_id=slot_data["task_id"],
                                        course_id=slot_data["course_id"],
                                        course_name=slot_data["course_name"],
                                        teacher_id=slot_data["teacher_id"],
                                        continuous_periods=slot_data["continuous_periods"],
                                        continuous_period_index=slot_data["continuous_period_index"],
                                        course_order=slot_data["course_order"],
                                        total_course_count=slot_data["total_course_count"],
                                        class_composition=slot_data["class_composition"],
                                        week=slot_data["week"],
                                        day=slot_data["day"],
                                        period=slot_data["period"],
                                        campus=slot_data["campus"],
                                        building_id=slot_data["building_id"],
                                        classroom_id=slot_data["classroom_id"],
                                        is_scheduled=slot_data["is_scheduled"],
                                        status=slot_data["status"]
                                    )
                                    db.session.add(schedule_result)
                                    saved_count += 1
                                else:
                                    print(f"警告: 时间槽数据格式不正确或缺少字段: {slot_data if isinstance(slot_data, dict) else type(slot_data)}")
                            except Exception as e:
                                print(f"保存排课结果时出错: {str(e)}")
                                continue
                                
                        if saved_count > 0:
                            success_count += 1
                            print(f"已保存任务 {task_id} 的 {saved_count} 个时间槽")
                    
                    # 提交事务
                    db.session.commit()
                    print(f"排课结果保存完成! 成功任务: {success_count}, 跳过任务: {skipped_count}")
                else:
                    print("未找到排课解决方案或task_results")
            except Exception as e:
                print(f"保存排课结果时出错: {str(e)}")
                import traceback
                traceback.print_exc()
                db.session.rollback()
            
            return jsonify({
                "status": "success",
                "message": "排课完成",
                "fitness_score": float(predicted_score),
                "statistics": {
                    "total_tasks": len(tasks),
                    "scheduled_tasks": len(scheduling_results.get("teaching_tasks", {})),
                    "fitness_scores": fitness_scores,
                    "resource_usage": resource_usage
                }
            })
        
        return jsonify({
            "status": "error",
            "message": "未能找到可行的排课方案"
        }), 400
        
    except Exception as e:
        logging.error(f"排课过程出错: {str(e)}")
        return jsonify({
            "status": "error",
            "message": f"排课过程出错: {str(e)}"
        }), 500