import os
import os
from datetime import datetime
import numpy as np
from dataclasses import dataclass
from typing import List, Dict, Set, Tuple
import random
import traceback
from pypinyin import lazy_pinyin
import time
import json
from app.models import (
    User, Major, MajorDirection, Course, Teacher, Classroom, Department,
    ScheduleTask, TeachingBuilding, VerificationCode, Class, ScheduleResults,
    SchedulingSession, SessionTaskAssociation, BasicSettings, ClassSchedule,
    ForbiddenSettings, PrioritySettings, SpecialRules, TimeConstraints,
    ScheduleTaskStatus
)
import pandas as pd
from flask import request, jsonify
from app.extensions import db, create_logger
from .lstm_models import RoomSelectionLSTM, TimeSlotSelectionLSTM
import math
import copy


@dataclass
class TimeSlot:
    week: int
    day: int
    period: int
    entity_type: str = None
    entity_id: str = None
    task_period_index: int = 1
    continuous_index: int = 1  # 在连排中是第几节课
    total_course_count: int = None
    classroom: str = None
    course_order: int = 1  # 当前是本课程的第几次课
    
    def __eq__(self, other):
        return (self.week == other.week and 
                self.day == other.day and 
                self.period == other.period and 
                self.entity_type == other.entity_type and 
                self.entity_id == other.entity_id)

    def __hash__(self):
        return hash((self.week, self.day, self.period, self.entity_type, self.entity_id))

    def __str__(self):
        return f"TimeSlot(week={self.week}, day={self.day}, period={self.period}, {self.entity_type}={self.entity_id})"

    def set_course_info(self, course_order, continuous_index, total_course_count):
        """设置课程相关信息"""
        self.course_order = course_order
        self.continuous_index = continuous_index
        self.total_course_count = total_course_count
        return self

    def set_classroom(self, classroom):
        """设置教室信息"""
        self.classroom = classroom
        return self



class ScheduleModel:
    # 添加类常量
    DEFAULT_TOTAL_PERIODS = 8
    DEFAULT_MORNING_PERIODS = 4
    DEFAULT_AFTERNOON_PERIODS = 4
    DEFAULT_EVENING_PERIODS = 0
    
    def __init__(self, session_id, classes, rooms, week_range):
        self.session_id = session_id
        self.classes = classes
        self.rooms = rooms
        self.week_range = week_range
        self.fitness_score = 0
        self.tasks = ScheduleTask.query.join(SessionTaskAssociation).filter(
            SessionTaskAssociation.session_id == self.session_id
        ).all()
        
        # 加载作息时间表
        self.class_schedule = ClassSchedule.query.filter_by(session_id=self.session_id).first()
        self.total_periods = self.class_schedule.total_periods if self.class_schedule else self.DEFAULT_TOTAL_PERIODS
        
        # 从BasicSettings加载配置
        self.settings = self._load_basic_settings()
        
        # 加载特殊规则
        self.special_rules = self._load_special_rules()
        
        # 初始化索引映射
        self.class_index = {class_obj.class_name: idx for idx, class_obj in enumerate(classes)}
        self.room_index = {room.classroom_name: idx for idx, room in enumerate(rooms)}
        
        # 初始化教师索引
        unique_teachers = set()
        for task in self.tasks:
            unique_teachers.add(task.teacher_id)
        self.teacher_index = {teacher_id: idx for idx, teacher_id in enumerate(sorted(unique_teachers))}
        
        # 初始化排课状态矩阵
        self.shape = (len(classes), len(rooms), week_range[1]-week_range[0]+1, 7, self.total_periods)
        self.schedule_matrix = np.zeros(self.shape, dtype=np.int8)
        self.task_assignment = {}  # 初始化任务分配字典
        
        # 初始化已占用时间槽的集合
        self.occupied_slots = {
            'class': {class_id: set() for class_id in self.class_index},
            'teacher': {teacher_id: set() for teacher_id in self.teacher_index},
            'room': {room.classroom_name: set() for room in rooms}
        }
        
        # 添加任务周数信息字典
        self.task_weeks = {}
        
        # 添加禁排设置缓存
        self.forbidden_settings_cache = self._load_forbidden_settings()
        # 初始化课表数据结构
        self.class_schedules = {}
        self.classroom_schedules = {}
        self.teacher_schedules = {}
        # 初始化班级、教师和教室的排课状态
        self._initialize_schedule_matrices()
        
        

        # 打印所有约束
        # self.print_constraints()

        # 添加任务结果记录
        self.task_results = {}  # 记录每个任务的排课结果

        # 添加失败记录字典
        self.failed_tasks = {}  # 记录排课失败的任务

        if not self.class_schedule:
            morning_periods = self.DEFAULT_MORNING_PERIODS
            afternoon_periods = self.DEFAULT_AFTERNOON_PERIODS
            self.period_divisions = {
                'morning': range(1, morning_periods + 1),
                'afternoon': range(morning_periods + 1, morning_periods + afternoon_periods + 1),
                'evening': range(self.total_periods + 1, self.total_periods + 1)  # 空范围
            }
        else:
            # 初始化时间段划分
            self.period_divisions = {
                'morning': range(1, self.class_schedule.morning_periods + 1),
                'afternoon': range(self.class_schedule.morning_periods + 1, 
                                self.class_schedule.morning_periods + self.class_schedule.afternoon_periods + 1),
                'evening': range(self.class_schedule.morning_periods + self.class_schedule.afternoon_periods + 1,
                                self.class_schedule.total_periods + 1)
            }

        # 添加时间约束缓存
        self.time_constraints_cache = self._load_time_constraints()

        # 初始化四个匹配度分数
        self.teacher_time_score = 0.0    # 教师时间匹配度
        self.class_time_score = 0.0      # 班级时间匹配度
        self.classroom_score = 0.0       # 教室匹配度
        self.resource_utilization_score = 0.0  # 资源利用度分数
        
        # 添加LSTM模型
        self.room_lstm = RoomSelectionLSTM()
        self.time_lstm = TimeSlotSelectionLSTM()

    def _initialize_schedule_matrices(self):
        """初始化班级、教师和教室的排课状态矩阵和索引"""
        start_week, end_week = self.week_range
        weeks_count = end_week - start_week + 1
        
        # 修改矩阵初始化，使用 total_periods
        self.class_matrix = np.zeros((len(self.classes), weeks_count, 7, self.total_periods), dtype=np.int8)
        self.room_matrix = np.zeros((len(self.rooms), weeks_count, 7, self.total_periods), dtype=np.int8)
        self.teacher_matrix = np.zeros((len(self.teacher_index), weeks_count, 7, self.total_periods), dtype=np.int8)

        # 创建详细的课表数据结构
        for class_obj in self.classes:
            self.class_schedules[class_obj.class_id] = {}
            for week in range(start_week, end_week + 1):
                self.class_schedules[class_obj.class_id][week] = {}
                for day in range(1, 8):
                    self.class_schedules[class_obj.class_id][week][day] = {}
                    for period in range(1, self.total_periods + 1):  # 修改这里
                        self.class_schedules[class_obj.class_id][week][day][period] = None

        # 修改教室课表初始化
        for room in self.rooms:
            self.classroom_schedules[room.classroom_name] = {}
            for week in range(start_week, end_week + 1):
                self.classroom_schedules[room.classroom_name][week] = {}
                for day in range(1, 8):
                    self.classroom_schedules[room.classroom_name][week][day] = {}
                    for period in range(1, self.total_periods + 1):  # 修改这里
                        self.classroom_schedules[room.classroom_name][week][day][period] = None

        # 修改教师课表初始化
        for teacher_id in self.teacher_index:
            self.teacher_schedules[teacher_id] = {}
            for week in range(start_week, end_week + 1):
                self.teacher_schedules[teacher_id][week] = {}
                for day in range(1, 8):
                    self.teacher_schedules[teacher_id][week][day] = {}
                    for period in range(1, self.total_periods + 1):  # 修改这里
                        self.teacher_schedules[teacher_id][week][day][period] = None

        print(f"Initialized schedule matrices for {len(self.classes)} classes, {len(self.rooms)} rooms, and {len(self.teacher_index)} teachers")

    def _load_basic_settings(self):
        """加载基本设置"""
        print('Loading basic settings')
        settings = BasicSettings.query.filter_by(session_id=self.session_id).first()
        if not settings:
            raise ValueError(f"Not found basic settings for session_id={self.session_id}")
            
        return settings

    def _load_special_rules(self):
        """加载特殊规则"""
        print('Loading special rules')
        rules = SpecialRules.query.filter_by(session_id=self.session_id).all()
        return rules

    def _load_forbidden_settings(self):
        print('Loading forbidden settings')
        forbidden_settings = {}
        
        # Load school-level forbidden settings
        school_settings = ForbiddenSettings.query.filter_by(
            session_id=self.session_id,
            entity_type='school'
        ).all()
        forbidden_settings['school'] = school_settings
        
        # Load teacher-level forbidden settings
        teacher_settings = ForbiddenSettings.query.filter_by(
            session_id=self.session_id,
            entity_type='teacher'
        ).all()
        forbidden_settings['teacher'] = {}
        for setting in teacher_settings:
            teacher_id = setting.entity_id
            if teacher_id not in forbidden_settings['teacher']:
                forbidden_settings['teacher'][teacher_id] = []
            forbidden_settings['teacher'][teacher_id].append(setting)
        
        # Load course-level forbidden settings
        course_settings = ForbiddenSettings.query.filter_by(
            session_id=self.session_id,
            entity_type='course'
        ).all()
        forbidden_settings['course'] = {}
        for setting in course_settings:
            course_id = setting.entity_id
            if course_id not in forbidden_settings['course']:
                forbidden_settings['course'][course_id] = []
            forbidden_settings['course'][course_id].append(setting)
        
        # Load class-level forbidden settings
        class_settings = ForbiddenSettings.query.filter_by(
            session_id=self.session_id,
            entity_type='class'
        ).all()
        forbidden_settings['class'] = {}
        for setting in class_settings:
            class_id = setting.entity_id
            if class_id not in forbidden_settings['class']:
                forbidden_settings['class'][class_id] = []
            forbidden_settings['class'][class_id].append(setting)
        
        # Print all loaded forbidden settings
        print("Loaded forbidden settings:")
        for entity_type, settings in forbidden_settings.items():
            print(f"{entity_type.capitalize()} level:")
            for setting in settings:
                print(f"  ID: {setting.id}, Weeks: {setting.weeks}, Days: {setting.days}, Periods: {setting.periods}")
        
        return forbidden_settings

    def create_schedule(self, tasks, seed=None):
        """使用给定的种子创建一个具体的排课方案"""
        print('Model starts to create schedule using seed:', seed)
        if seed is not None:
            random.seed(seed)
            np.random.seed(seed)
        
        # 应用基本设置
        if self.settings.clear_existing_schedule:
            print('Clearing existing_schedule')
            self.clear_existing_schedule()
        
        # 处理连排设置
        tasks = self._process_consecutive_settings(tasks)
        
        # 依次安排每个任务
        success_count = 0
        try:
            from app.models import ScheduleTaskStatus
            from app.extensions import db
            task_status = ScheduleTaskStatus.query.filter_by(session_id=self.session_id).first()
        except Exception as e:
            print(f"获取任务状态记录时出错: {str(e)}")
            task_status = None
            
        for task in tasks:
            print('==================================')
            success = self._assign_task(task, seed)
            if success:
                success_count += 1
            
            # 无论成功失败都更新已完成任务数
            if task_status:
                try:
                    task_status.completed_tasks += 1
                    db.session.commit()
                    status_text = "成功" if success else "失败"
                    print(f"任务{status_text}，已完成任务数: {task_status.completed_tasks}/{task_status.total_tasks}")
                except Exception as e:
                    print(f"更新已完成任务数时出错: {str(e)}")
                    try:
                        db.session.rollback()
                    except:
                        pass
        
        print('\n==================================')
        print('Failed Tasks Summary:')
        print(f'Total tasks: {len(tasks)}')
        print(f'Success tasks: {success_count}')
        print(f'Failed tasks: {len(self.failed_tasks)}')
        
        # 按失败类型统计
        failure_types = {}
        for task_id, info in self.failed_tasks.items():
            failure_type = info['failure_type']
            if failure_type not in failure_types:
                failure_types[failure_type] = 0
            failure_types[failure_type] += 1
        
        print('\nFailure Type Statistics:')
        if failure_types.items:
            for failure_type, count in failure_types.items():
                print(f'- {failure_type}: {count} tasks')
        
        # 打印详细的失败任务信息
        if self.failed_tasks:
            print('\nFailed Tasks Details:')
            self.print_failed_tasks()
        
        return success_count == len(tasks)

    def _process_consecutive_settings(self, tasks):
        """处理任务的连排设置，计算所需课次数
        week_hours格式：
        1. '10-18:2' - 指定周次范围和每周课时数，按照周次范围和每周课时数计算
        2. ':2' - 只指定每周课时数，根据open_hours计算所需周数
        3. '10-18:' - 只指定周次范围，根据open_hours计算每周所需课时数
        4. '5-8:2,13-16:2' - 多段周次范围，每段指定每周课时数
        """
        print(f"consecutive_settings: {self.settings.consecutive_settings}")
        for task in tasks:
            # 获取连排设置
            consecutive_settings = self.settings.consecutive_settings or {}
            course_settings = consecutive_settings.get(str(task.course_code), {})
            
            # 设置连排节次
            if not task.consecutive_periods:
                task.consecutive_periods = course_settings.get('periods', 2)
            consecutive_periods = int(task.consecutive_periods)
                
            # 处理week_hours
            if task.week_hours:
                # 分割多段week_hours
                week_hours_segments = task.week_hours.split(',')
                total_arranged_hours = 0
                total_weeks = 0
                
                # 检查是否只有冒号的情况
                if task.week_hours.strip() == ':':
                    # 使用全部周次范围
                    start_week, end_week = self.week_range
                    total_weeks = end_week - start_week + 1
                    total_arranged_hours = task.open_hours
                    task.required_times = task.open_hours // consecutive_periods
                    print(f"只有冒号的情况：使用全部周次范围（{total_weeks}周），总课时{total_arranged_hours}")
                else:
                    for segment in week_hours_segments:
                        parts = segment.strip().split(':')
                        weeks_part = parts[0]
                        weekly_hours_part = parts[1] if len(parts) > 1 else None
                        
                        # 情况1：同时指定周次范围和每周课时数 '10-18:2'
                        if weeks_part and '-' in weeks_part and weekly_hours_part:
                            start_week, end_week = map(int, weeks_part.split('-'))
                            segment_weeks = end_week - start_week + 1
                            weekly_hours = int(weekly_hours_part)
                            total_arranged_hours += segment_weeks * weekly_hours
                            total_weeks += segment_weeks
                            print(f"段 {segment}: {segment_weeks}周 * {weekly_hours}课时/周 = {segment_weeks * weekly_hours}总课时")
                        
                        # 情况2：只指定每周课时数 ':2'
                        elif not weeks_part and weekly_hours_part:
                            weekly_hours = int(weekly_hours_part)
                            # 根据总课时和每周课时计算需要的周数
                            needed_weeks = math.ceil(task.open_hours / weekly_hours)
                            total_arranged_hours = needed_weeks * weekly_hours
                            total_weeks = needed_weeks
                            print(f"只指定每周课时：需要{needed_weeks}周完成，每周{weekly_hours}课时")
                            break  # 这种情况只处理一次
                        
                        # 情况3：只指定周次范围 '10-18:'
                        elif weeks_part and '-' in weeks_part and not weekly_hours_part:
                            start_week, end_week = map(int, weeks_part.split('-'))
                            segment_weeks = end_week - start_week + 1
                            total_weeks += segment_weeks
                            total_arranged_hours = task.open_hours
                            # 直接计算所需排课次数
                            task.required_times = task.open_hours // consecutive_periods
                            print(f"只指定周次范围：{segment_weeks}周内完成，每周约{task.open_hours/segment_weeks:.1f}课时")
                            print(f"所需排课次数：{task.required_times}次")
                            break  # 这种情况只处理一次
                        
                        else:
                            # 格式错误，使用默认处理
                            total_arranged_hours = task.open_hours
                            task.required_times = task.open_hours // consecutive_periods
                            print(f"week_hours格式错误：{task.week_hours}，使用默认处理")
                            break
            else:
                # 情况4：week_hours为空，使用全部周次范围
                start_week, end_week = self.week_range
                total_weeks = end_week - start_week + 1
                total_arranged_hours = task.open_hours
                task.required_times = task.open_hours // consecutive_periods
                print(f"未指定week_hours，使用全部周次范围：{total_weeks}周内完成，每周约{task.open_hours/total_weeks:.1f}课时")
                print(f"所需排课次数：{task.required_times}次")
            
            # 检查总安排课时是否达到open_hours
            if total_arranged_hours < task.open_hours:
                print(f"警告: 任务 {task.task_id} 总安排课时({total_arranged_hours})小于要求课时({task.open_hours})")
                self.failed_tasks[task.task_id] = {
                    'task_info': {
                        'course_name': task.course_name,
                        'teacher_id': task.teacher_id,
                        'class_composition': task.class_composition
                    },
                    'failure_reason': f"总安排课时({total_arranged_hours})小于要求课时({task.open_hours})",
                    'failure_type': 'insufficient_total_hours'
                }
                task.required_times = 0  # 将任务标记为失败
            else:
                # 确保在所有情况下都设置 required_times
                if not hasattr(task, 'required_times') or task.required_times is None:
                    task.required_times = task.open_hours // consecutive_periods
            
            print(f"Task {task.task_id} ({task.course_name}) calculates the required class times:")
            print(f"- Week hours format: {task.week_hours}")
            print(f"- Total hours: {task.open_hours}")
            print(f"- Requires {task.required_times} times")
            
            # 将结果存入类属性字典
            self.task_weeks[task.task_id] = {
                'required_times': task.required_times,
                'consecutive_periods': consecutive_periods
            }
        
        if self.task_weeks:
            print("\nProcessed tasks:")
            for task_id, info in self.task_weeks.items():
                print(f"Task {task_id}: {info['required_times']} times, {info['consecutive_periods']} consecutive periods per class")
        else:
            print("\nNo tasks to process")
        
        return tasks

    def _assign_task(self, task, seed=None):
        """Assign time and classroom for a task"""
        try:
            if seed is not None:
                random.seed(seed)
                np.random.seed(seed)

            # Get forbidden time slots for the task
            forbidden_slots = self._get_forbidden_time_slots(task)

            # 1. Classroom assignment strategy
            if task.assigned_room:
                # Case: Specified classroom - 如果指定了教室，则尝试在该教室安排，失败就直接标记失败
                result = self._assign_with_specified_rooms(task, forbidden_slots, task.assigned_room)
                if not result:
                    self.failed_tasks[task.task_id] = {
                        'task_info': {
                            'course_name': task.course_name,
                            'teacher_id': task.teacher_id,
                            'class_composition': task.class_composition
                        },
                        'failure_reason': f"无法在指定教室 {task.assigned_room} 安排课程",
                        'failure_type': 'specified_room_unavailable'
                    }
                    return False
            elif self.settings.use_fixed_classroom:
                # Case: Fixed classroom required - 未指定教室时，如果排课失败，尝试其他教室
                suitable_rooms = self._select_suitable_room(task)
                if not suitable_rooms:
                    self.failed_tasks[task.task_id] = {
                        'task_info': {
                            'course_name': task.course_name,
                            'teacher_id': task.teacher_id,
                            'class_composition': task.class_composition
                        },
                        'failure_reason': "找不到合适的教室",
                        'failure_type': 'no_suitable_room'
                    }
                    return False

                # Try each suitable room - 尝试每个合适的教室
                success = False
                tried_rooms = []
                
                for room in suitable_rooms:
                    tried_rooms.append(room.classroom_name)
                    if self._assign_with_specified_rooms(task, forbidden_slots, room.classroom_name):
                        success = True
                        break
                
                # 如果第一轮排课失败且有多个教室可选，再尝试一次其他可能的教室
                if not success and len(suitable_rooms) > 1:
                    print(f"第一轮排课失败，尝试重新选择教室...")
                    
                    # 获取新的候选教室（可能条件会有变化）
                    new_suitable_rooms = self._select_suitable_room(task)
                    
                    for room in new_suitable_rooms:
                        # 跳过已经尝试过的教室
                        if room.classroom_name in tried_rooms:
                            continue
                            
                        if self._assign_with_specified_rooms(task, forbidden_slots, room.classroom_name):
                            print(f"成功在新选择的教室 {room.classroom_name} 安排课程")
                            success = True
                            break
                
                if not success:
                    self.failed_tasks[task.task_id] = {
                        'task_info': {
                            'course_name': task.course_name,
                            'teacher_id': task.teacher_id,
                            'class_composition': task.class_composition
                        },
                        'failure_reason': "所有合适的教室都无法安排",
                        'failure_type': 'all_suitable_rooms_failed'
                    }
                    return False

            return True

        except Exception as e:
            self.failed_tasks[task.task_id] = {
                'task_info': {
                    'course_name': task.course_name,
                    'teacher_id': task.teacher_id,
                    'class_composition': task.class_composition
                },
                'failure_reason': f"排课过程发生错误: {str(e)}",
                'failure_type': 'system_error'
            }
            return False

    def _select_suitable_room(self, task):
        """选择适合的教室"""
        # 1. 获取候选教室（保持原有的硬约束筛选）
        suitable_rooms = self._get_candidate_rooms(task)
        if not suitable_rooms:
            return []

        # 2. 准备特征
        room_features = []
        task_features = self.room_lstm.prepare_task_features(task)
        
        for room_tuple in suitable_rooms:
            room = room_tuple[0]  # 从元组中获取Classroom对象
            room_feature = self.room_lstm.prepare_room_features(room, task, self)
            room_features.append(room_feature)
            
        # 3. LSTM预测
        room_scores = self.room_lstm.model.predict([
            np.array([room_features]),  # 添加batch维度
            np.array([task_features])   # 添加batch维度
        ])
        
        # 4. 排序并返回教室
        room_scores = room_scores.flatten()
        sorted_indices = np.argsort(room_scores)[::-1]
        return [suitable_rooms[i][0] for i in sorted_indices]  # 返回排序后的Classroom对象

    def _select_time_slots(self, patterns, required_times, consecutive_periods, 
                          specified_weeks=None, max_times_per_week=float('inf'), task=None):
        """选择时间槽
        
        Args:
            patterns: 可用的时间模式列表
            required_times: 需要的课时数
            consecutive_periods: 连排课时数
            specified_weeks: 指定的周次列表（可选）
            max_times_per_week: 每周最大课时数（可选）
            task: 排课任务对象
        """
        try:
            # 首先检查required_times是否为0（任务已被标记为失败）
            if required_times <= 0:
                print("任务已被标记为失败，不进行时间槽选择")
                return []
                
            if not patterns or not task:
                print("没有可用的时间模式或任务为空")
                return []
        
            # 确保consecutive_periods是整数
            try:
                consecutive_periods = int(consecutive_periods)
            except (ValueError, TypeError):
                print(f"连排课时数格式错误: {consecutive_periods}，使用默认值2")
                consecutive_periods = 2
            
            print(f"\n开始选择时间槽:")
            print(f"可用模式数量: {len(patterns)}")
            print(f"需要次数: {required_times}")
            print(f"连排课时数: {consecutive_periods}")
            
            # 解析week_hours来获取周次范围和每周课时数
            weekly_hours = None
            if task.week_hours:
                # 分割多段week_hours
                week_hours_segments = task.week_hours.split(',')
                specified_weeks = []
                
                for segment in week_hours_segments:
                    parts = segment.strip().split(':')
                    weeks_part = parts[0]
                    weekly_hours_part = parts[1] if len(parts) > 1 else None
                    
                    # 解析周次范围
                    if weeks_part and '-' in weeks_part:
                        start_week, end_week = map(int, weeks_part.split('-'))
                        specified_weeks.extend(list(range(start_week, end_week + 1)))
                    
                    # 解析每周课时数（使用第一段的有效值）
                    if weekly_hours_part and weekly_hours is None:
                        try:
                            weekly_hours = int(weekly_hours_part)
                        except ValueError:
                            weekly_hours = None
                
                # 对周次列表进行排序和去重
                if specified_weeks:
                    specified_weeks = sorted(list(set(specified_weeks)))
            
            print(f"指定周次: {specified_weeks}")
            print(f"每周课时数: {weekly_hours}")
            
            # 1. 按固定时间模式对patterns进行分组
            fixed_patterns = {}  # {(day, period): pattern}
            for pattern in patterns:
                key = (pattern['day'], pattern['period'])
                if key not in fixed_patterns:
                    fixed_patterns[key] = {
                        'day': pattern['day'],
                        'period': pattern['period'],
                        'weeks': pattern['weeks'].copy(),
                        'consecutive_available_weeks': []  # 存储连续可用的周次组
                    }
                else:
                    # 合并周次并保持有序
                    fixed_patterns[key]['weeks'].extend(pattern['weeks'])
                    fixed_patterns[key]['weeks'] = sorted(list(set(fixed_patterns[key]['weeks'])))

            print(f"\n发现 {len(fixed_patterns)} 个固定时间模式")
            
            # 2. 分析每个固定时间模式的周次覆盖情况
            for key, pattern in fixed_patterns.items():
                weeks = pattern['weeks']
                if specified_weeks:
                    # 只保留指定周次范围内的周次
                    weeks = [w for w in weeks if w in specified_weeks]
                    pattern['weeks'] = weeks  # 更新pattern中的weeks
                
                # 查找连续的周次组
                consecutive_groups = []
                current_group = []
                
                for i, week in enumerate(weeks):
                    if not current_group or week == current_group[-1] + 1:
                        current_group.append(week)
                    else:
                        if len(current_group) >= 1:  # 允许单周的组
                            consecutive_groups.append(current_group.copy())
                        current_group = [week]
                
                # 处理最后一组
                if current_group and len(current_group) >= 1:
                    consecutive_groups.append(current_group)
                
                pattern['consecutive_available_weeks'] = consecutive_groups
                
                # print(f"\n时间模式 - 星期{pattern['day']}第{pattern['period']}节:")
                # print(f"- 总可用周次: {len(weeks)}周")
                # print(f"- 连续可用周次组: {len(consecutive_groups)}组")
                # for group in consecutive_groups:
                #     print(f"  * 第{group[0]}-{group[-1]}周 (共{len(group)}周)")
            
            # 3. 评估每个固定时间模式
            pattern_scores = []
            for key, pattern in fixed_patterns.items():
                # 如果没有可用的周次组，跳过
                if not pattern['consecutive_available_weeks']:
                    continue
                
                # 创建示例时间槽用于特征生成
                sample_slot = TimeSlot(
                    week=pattern['consecutive_available_weeks'][0][0],  # 使用第一组的第一周
                    day=pattern['day'],
                    period=pattern['period']
                )
                
                # 计算周次覆盖率得分
                total_available_weeks = sum(len(group) for group in pattern['consecutive_available_weeks'])
            
                # 如果指定了每周课时数，调整覆盖率计算
                if weekly_hours:
                    needed_weeks = required_times
                    # 防止除零错误
                    coverage_score = min(total_available_weeks / max(needed_weeks, 1), 1.0)
                else:
                    # 防止除零错误
                    coverage_score = min(total_available_weeks / max(required_times, 1), 1.0)
                
                # 准备特征并预测分数
                try:
                    time_feature = self.time_lstm.prepare_time_features(sample_slot, task, self)
                    time_features = np.array([time_feature]).reshape(1, 1, -1)
                    task_features = np.array(self.time_lstm.prepare_task_features(task)).reshape(1, -1)
                    lstm_score = self.time_lstm.model.predict([time_features, task_features], verbose=0)[0][0]
                    
                    # 综合评分（LSTM分数占70%，覆盖率占30%）
                    final_score = lstm_score * 0.7 + coverage_score * 0.3
                    
                    pattern_scores.append({
                        'day': pattern['day'],
                        'period': pattern['period'],
                        'consecutive_available_weeks': pattern['consecutive_available_weeks'],
                        'coverage_score': coverage_score,
                        'lstm_score': lstm_score,
                        'final_score': final_score
                    })
                    
                except Exception as e:
                    print(f"计算模式分数时出错: {str(e)}")
                    continue
            
            # 4. 按最终分数排序
            pattern_scores.sort(key=lambda x: x['final_score'], reverse=True)
            
            # 5. 选择最佳的固定时间模式
            selected_slots = []
            remaining_times = required_times
            
            for pattern in pattern_scores:
                if remaining_times <= 0:
                    break
                
                day = pattern['day']
                period = pattern['period']
                
                # 遍历所有可用的周次组
                for week_group in pattern['consecutive_available_weeks']:
                    if remaining_times <= 0:
                        break
                        
                    # 如果指定了每周课时数，确保每周不超过指定课时
                    if weekly_hours:
                        # 为每周分配指定的课时数
                        for week in week_group:
                            if remaining_times <= 0:
                                break
                            
                            # 检查本周已安排的课时数
                            week_slots = [s for s in selected_slots if s.week == week]
                            if len(week_slots) // consecutive_periods >= weekly_hours:
                                continue  # 本周已达到指定课时数，跳过
                                
                            # 创建本周的时间槽
                            week_slots = []
                            slots_valid = True
                            
                            # 创建连续时间槽
                            for offset in range(consecutive_periods):
                                slot = TimeSlot(
                                    week=week,
                                    day=day,
                                    period=period + offset,
                                    continuous_index=offset + 1,
                                    total_course_count=required_times,
                                    course_order=len(selected_slots) // consecutive_periods + 1
                                )
                                
                                # 检查时间槽是否可用
                                if not self._check_continuous_slots_available([slot], task):
                                    slots_valid = False
                                    break
                                week_slots.append(slot)
                            
                            if slots_valid:
                                selected_slots.extend(week_slots)
                                remaining_times -= 1
                                # 标记这些时间槽为已占用
                                self._mark_slots_as_occupied(week_slots, task)
                    else:
                        # 不限制每周课时数，直接分配
                        needed_weeks = min(remaining_times, len(week_group))
                        selected_weeks = week_group[:needed_weeks]
                        
                        # 为每个选中的周次创建时间槽
                        for week in selected_weeks:
                            week_slots = []
                            slots_valid = True
                            
                            # 创建连续时间槽
                            for offset in range(consecutive_periods):
                                slot = TimeSlot(
                                    week=week,
                                    day=day,
                                    period=period + offset,
                                    continuous_index=offset + 1,
                                    total_course_count=required_times,
                                    course_order=len(selected_slots) // consecutive_periods + 1
                                )
                                
                                # 检查时间槽是否可用
                                if not self._check_continuous_slots_available([slot], task):
                                    slots_valid = False
                                    break
                                week_slots.append(slot)
                            
                            if slots_valid:
                                selected_slots.extend(week_slots)
                                remaining_times -= 1
                                # 标记这些时间槽为已占用
                                self._mark_slots_as_occupied(week_slots, task)
            
            # 6. 验证结果
            if len(selected_slots) != required_times * consecutive_periods:
                print(f"\n警告: 未能找到足够的时间槽。需要: {required_times}，找到: {len(selected_slots)//consecutive_periods}")
                return []
            
            # 7. 输出选择的时间槽
            print("\n最终选择的时间槽:")
            current_week = None
            for slot in sorted(selected_slots, key=lambda x: (x.week, x.day, x.period)):
                if slot.week != current_week:
                    current_week = slot.week
                    print(f"\n第{slot.week}周:")
                print(f"  星期{slot.day} 第{slot.period}节")
            
            return selected_slots

        except Exception as e:
            print(f"选择时间槽时出错: {str(e)}")
            import traceback
            traceback.print_exc()
            return []

    def _check_continuous_slots_available(self, slots, task):
        """检查连续时间槽是否可用"""
        for slot in slots:
            # 检查教师时间冲突
            if slot in self.occupied_slots['teacher'].get(task.teacher_id, set()):
                return False
                
            # 检查班级时间冲突
            for class_id in task.class_composition.split(','):
                if slot in self.occupied_slots['class'].get(class_id, set()):
                    return False
        
        return True

    def _mark_slots_as_occupied(self, slots, task):
        """标记时间槽为已占用"""
        for slot in slots:
            # 标记教师时间槽
            if task.teacher_id not in self.occupied_slots['teacher']:
                self.occupied_slots['teacher'][task.teacher_id] = set()
            self.occupied_slots['teacher'][task.teacher_id].add(slot)
            
            # 标记班级时间槽
            for class_id in task.class_composition.split(','):
                if class_id not in self.occupied_slots['class']:
                    self.occupied_slots['class'][class_id] = set()
                self.occupied_slots['class'][class_id].add(slot)
                
            # 标记教室时间槽
            # 从task.room_id或者传递的参数中获取教室ID
            room_id = getattr(task, 'room_id', None)
            
            # 如果使用了教室选择器，则使用选择的教室ID
            if hasattr(slot, 'classroom') and slot.classroom:
                room_id = slot.classroom
                
            # 确保有教室ID
            if room_id and room_id in self.occupied_slots['room']:
                self.occupied_slots['room'][room_id].add(slot)

    def _get_candidate_rooms(self, task):
        """获取所有可能的教室，并计算相关特征
        
        Args:
            task: 排课任务对象
            
        Returns:
            List[Tuple[Classroom, Dict]]: 返回教室对象和其特征的列表
        """
        try:
            print(f"\n开始为任务 {task.task_id} ({task.course_name}) 筛选教室")
            
            # 1. 基础查询
            query = Classroom.query
            
            # 2. 容量约束筛选
            if self.settings.enforce_capacity and task.class_size:
                query = query.filter(Classroom.max_class_capacity >= task.class_size)
                print(f"应用容量约束: 班级人数 {task.class_size}")
            
            # 3. 校区约束筛选（如果有）
            if task.campus:
                query = query.filter(Classroom.campus == task.campus)
                print(f"应用校区约束: {task.campus}")
                
            # 3.1 教室类型筛选（如果有指定教室类型且没有指定教室）
            if task.assigned_room_type and not task.assigned_room:
                query = query.filter(Classroom.classroom_type == task.assigned_room_type)
                print(f"应用教室类型约束: {task.assigned_room_type}")
            
            # 4. 获取初步筛选后的教室列表
            candidate_rooms = query.all()
            if not candidate_rooms:
                print("没有找到满足基本条件的教室")
                return []
                
            print(f"初步筛选后的教室数量: {len(candidate_rooms)}")
            
            # 5. 计算每个教室的特征
            rooms_with_features = []
            start_week, end_week = self.week_range
            total_time_slots = (end_week - start_week + 1) * 5 * self.total_periods  # 总时间槽数
            
            for room in candidate_rooms:
                try:
                    # 5.1 计算空闲时间比例
                    room_idx = self.room_index.get(room.classroom_name)
                    if room_idx is not None:
                        occupied_slots = np.count_nonzero(self.room_matrix[room_idx])
                        free_time_ratio = 1 - (occupied_slots / total_time_slots)
                    else:
                        free_time_ratio = 1.0  # 如果找不到索引，假设完全空闲
                    
                    # 5.2 计算容量匹配度
                    if task.class_size and room.max_class_capacity:
                        capacity_ratio = task.class_size / room.max_class_capacity
                        # 最佳利用率在0.7-0.9之间
                        if 0.7 <= capacity_ratio <= 0.9:
                            capacity_match = 1.0
                        elif 0.5 <= capacity_ratio < 0.7:
                            capacity_match = 0.8
                        elif 0.9 < capacity_ratio <= 1.0:
                            capacity_match = 0.6
                        else:
                            capacity_match = 0.4
                    else:
                        capacity_match = 0.8  # 默认较高的匹配度
                    
                    # 5.3 检查是否是学生用过的教室
                    is_used_by_students = False
                    if self.settings.centralize_class_classrooms:
                        used_rooms = self._get_class_used_rooms(task.class_composition.split(','))
                        is_used_by_students = any(r.classroom_id == room.classroom_id for r in used_rooms)
                    
                    # 5.4 检查教室可用时间是否满足要求课时
                    required_slots = task.open_hours
                    if task.consecutive_periods:
                        required_slots = required_slots * int(task.consecutive_periods)
                    
                    available_slots = total_time_slots - occupied_slots
                    if available_slots < required_slots:
                        print(f"教室 {room.classroom_name} 可用时间槽({available_slots})不足以满足课程要求({required_slots})")
                        continue
                    
                    # 5.5 组合特征
                    features = {
                        'free_time_ratio': free_time_ratio,
                        'capacity_match': capacity_match,
                        'is_used_by_students': 1.0 if is_used_by_students else 0.0,
                        'available_slots': available_slots
                    }
                    
                    rooms_with_features.append((room, features))
                    
                except Exception as e:
                    print(f"计算教室 {room.classroom_name} 特征时出错: {str(e)}")
                    continue
            
            # 6. 根据特征进行排序（可选）
            if rooms_with_features:
                rooms_with_features.sort(
                    key=lambda x: (
                        x[1]['is_used_by_students'],  # 优先选择学生用过的教室
                        x[1]['capacity_match'],       # 其次是容量匹配度
                        x[1]['free_time_ratio']      # 最后是空闲时间比例
                    ),
                    reverse=True
                )
                
            print(f"最终筛选后的教室数量: {len(rooms_with_features)}")
            return rooms_with_features
            
        except Exception as e:
            print(f"筛选教室时出错: {str(e)}")
            import traceback
            traceback.print_exc()
            return []

    def _get_class_used_rooms(self, class_ids):
        """获取班级已使用的教室"""
        try:
            # 创建一个列表来存储已使用的教室
            used_rooms = []
            
            # 对每个班级ID单独查询
            for class_id in class_ids:
                # 查询包含这个班级的课程使用的教室
                query = Classroom.query.join(
                    ScheduleResults, 
                    ScheduleResults.classroom_id == Classroom.classroom_id
                ).filter(
                    ScheduleResults.session_id == self.session_id,
                    # 使用LIKE操作符查找包含该班级ID的记录
                    ScheduleResults.class_composition.like(f'%{class_id}%')
                ).distinct()
                
                # 将结果添加到列表中
                class_rooms = query.all()
                used_rooms.extend(class_rooms)
            
            # 去重
            unique_room_ids = set()
            unique_rooms = []
            for room in used_rooms:
                if room.classroom_id not in unique_room_ids:
                    unique_room_ids.add(room.classroom_id)
                    unique_rooms.append(room)
            
            return unique_rooms
        except Exception as e:
            print(f"获取班级已用教室时出错: {str(e)}")
            import traceback
            traceback.print_exc()
            return []

    def _get_teacher_used_rooms(self, teacher_id):
        """获取教师已使用的教室"""
        try:
            return Classroom.query.join(ScheduleResults).filter(
                ScheduleResults.session_id == self.session_id,
                ScheduleResults.teacher_id == teacher_id
            ).distinct().all()
        except Exception as e:
            print(f"获取教师已用教室时出错: {str(e)}")
            return []

    def _parse_time_constraints(self, time_str: str) -> Set[TimeSlot]:
        """解析时间约束字符串，返回TimeSlot集合"""
        time_slots = set()
        try:
            constraints = eval(time_str)  # 假设格式为 [(week,day,period), ...]
            for week, day, period in constraints:
                time_slots.add(TimeSlot(week, day, period))
        except:
            pass  # 解析失败时返回空集合
        return time_slots

    def _is_room_available(self, room_id: str, time_slots: List[TimeSlot]) -> bool:
        """快速检查教室是否可用"""
        try:
            # 检查教室在occupied_slots中的占用情况
            room_occupied_slots = self.occupied_slots['room'].get(room_id, set())
            
            # 检查每个时间槽是否已被占用
            for slot in time_slots:
                # 1. 检查教室占用集合
                if slot in room_occupied_slots:
                    print(f"教室 {room_id} 在时间槽 {slot} 已被占用(从occupied_slots)")
                    return False
                
                # 2. 检查教室矩阵
                room_idx = self.room_index.get(room_id)
                if room_idx is not None:
                    if self.room_matrix[room_idx][slot.week-1][slot.day-1][slot.period-1] != 0:
                        print(f"教室 {room_id} 在时间槽 {slot} 已被占用(从room_matrix)")
                        return False
                        
            return True
            
        except Exception as e:
            print(f"检查教室 {room_id} 可用性时出错: {str(e)}")
            return False

    def update_schedule(self, task, time_slots: List[TimeSlot], room_id: str):
        """更新排课矩阵"""
        try:
            # 从class_composition中获取所有班级名称
            class_names = [name.strip() for name in task.class_composition.split(',')]
            if not class_names:
                print(f"警告: 在class_composition中未找到班级名称: {task.class_composition}")
                return
            
            # 获取所有班级的索引
            class_indices = []
            for class_name in class_names:
                class_index = self.class_index.get(class_name)
                if class_index is None:
                    print(f"警告: 在class_index中未找到班级 {class_name}")
                    print(f"任务class_composition: {task.class_composition}")
                    print(f"任务class_id: {task.class_id}")
                    continue
                class_indices.append(class_index)
            
            # 获取教师索引
            teacher_index = self.teacher_index.get(task.teacher_id)
            if teacher_index is None:
                print(f"警告: 在teacher_index中未找到教师 {task.teacher_id}")
                
            # 获取教室索引
            room_index = self.room_index.get(room_id)
            if room_index is None:
                print(f"警告: 在room_index中未找到教室 {room_id}")
                
            # 更新排课矩阵
            for slot in time_slots:
                week_idx = slot.week - 1  # 转换为0基索引
                day_idx = slot.day - 1
                period_idx = slot.period - 1
                
                # 检查索引是否有效
                if not self._check_valid_indices(week_idx, day_idx, period_idx):
                    print(f"警告: 索引无效 week={week_idx+1}, day={day_idx+1}, period={period_idx+1}")
                    continue
                
                # 更新班级矩阵
                for class_idx in class_indices:
                    self.class_matrix[class_idx, week_idx, day_idx, period_idx] = task.task_id
                    
                # 更新教师矩阵
                if teacher_index is not None:
                    self.teacher_matrix[teacher_index, week_idx, day_idx, period_idx] = task.task_id
                    
                # 更新教室矩阵
                if room_index is not None:
                    self.room_matrix[room_index, week_idx, day_idx, period_idx] = task.task_id
                
                # 更新占用时段信息
                slot.classroom = room_id  # 为时间槽设置教室信息
                
                # 标记教师占用的时间槽
                if task.teacher_id not in self.occupied_slots['teacher']:
                    self.occupied_slots['teacher'][task.teacher_id] = set()
                self.occupied_slots['teacher'][task.teacher_id].add(slot)
                
                # 标记班级占用的时间槽
                for class_id in class_names:
                    if class_id not in self.occupied_slots['class']:
                        self.occupied_slots['class'][class_id] = set()
                    self.occupied_slots['class'][class_id].add(slot)
                
                # 标记教室占用的时间槽
                if room_id not in self.occupied_slots['room']:
                    self.occupied_slots['room'][room_id] = set()
                self.occupied_slots['room'][room_id].add(slot)
                
            # 更新任务分配记录
            self.task_assignment[task.task_id] = {
                'time_slots': time_slots,
                'room_id': room_id
            }
            
            # 查找教室和教学楼的详细信息
            room = next((r for r in self.rooms if r.classroom_name == room_id), None)
            if not room:
                print(f"警告: 未找到教室 {room_id}")
                return
                
            # 查找教学楼
            building = TeachingBuilding.query.filter_by(
                building_name=room.teaching_building
            ).first()
            if not building:
                print(f"警告: 未找到教学楼 {room.teaching_building}")
                return
            
            # 查找课程信息获取正确的course_id
            course = Course.query.filter_by(course_code=task.course_code).first()
            if not course:
                print(f"警告: 未找到课程编码 {task.course_code}")
                # 如果找不到课程，仍然继续使用course_code
                course_id = task.course_code
            else:
                course_id = course.course_id
            
            # 准备时间槽数据
            formatted_slots = []
            for i, slot in enumerate(time_slots):
                formatted_slots.append({
                    "session_id": self.session_id,
                    "task_id": task.task_id,
                    "course_id": course_id,  # 使用查询到的course_id
                    "course_name": task.course_name,
                    "teacher_id": task.teacher_id,
                    "continuous_periods": task.consecutive_periods,
                    "continuous_period_index": i+1,  # 从1开始编号
                    "course_order": slot.course_order,
                    "total_course_count": slot.total_course_count,
                    "class_composition": task.class_composition,
                    "week": slot.week,
                    "day": slot.day,
                    "period": slot.period,
                    "campus": room.campus,
                    "building_id": building.building_id,
                    "classroom_id": room.classroom_id,
                    "is_scheduled": True,
                    "status": "active"
                })
            
            # 更新task_results，供后续直接使用
            self.task_results[task.task_id] = formatted_slots
            
        except Exception as e:
            print(f"更新排课矩阵时出错: {str(e)}")
            import traceback
            traceback.print_exc()

    def _check_valid_indices(self, week_idx: int, day_idx: int, period_idx: int) -> bool:
        """检查矩阵索引是否有效
        
        Args:
            week_idx: 周次索引（从0开始）
            day_idx: 日期索引（从0开始）
            period_idx: 节次索引（从0开始）
            
        Returns:
            bool: 索引是否有效
        """
        try:
            # 获取矩阵维度
            _, weeks, days, periods = self.class_matrix.shape
            
            # 检查索引范围
            if not (0 <= week_idx < weeks):
                print(f"无效的周次索引: {week_idx}, 应在范围 [0, {weeks-1}]")
                return False
                
            if not (0 <= day_idx < days):
                print(f"无效的日期索引: {day_idx}, 应在范围 [0, {days-1}]")
                return False
                
            if not (0 <= period_idx < periods):
                print(f"无效的节次索引: {period_idx}, 应在范围 [0, {periods-1}]")
                return False
                
            return True
            
        except Exception as e:
            print(f"检查索引有效性时出错: {str(e)}")
            return False

    def get_task_result(self, task_id):
        """获取指定任务的排课结果"""
        return self.task_results.get(task_id)
    
    def get_all_results(self):
        """获取所有任务的排课结果"""
        return self.task_results

    def get_schedule_conflicts(self, entity_id: str, entity_type: str, 
                             time_slots: List[TimeSlot], consecutive_periods: int) -> List[str]:
        """检查并返回时间冲突"""
        conflicts = []
        matrix = getattr(self, f"{entity_type}_matrix")
        index = getattr(self, f"{entity_type}_index")[entity_id]
        
        for slot in time_slots:
            for i in range(consecutive_periods):
                if matrix[index, slot.week-1, slot.day-1, slot.period-1+i] != 0:
                    conflicts.append(f"Week {slot.week} Day {slot.day} Period {slot.period+i}")
                    
        return conflicts

    def save_schedule_results(self, results):
        """保存排课结果到数据库"""
        try:
            print("Starting to save schedule results to database...")
            
            # 先清空当前session的所有排课结果
            print(f"Clearing existing schedule results for session_id={self.session_id}...")
            ScheduleResults.query.filter_by(session_id=self.session_id).delete()
            db.session.commit()
            print("Successfully cleared existing schedule results")
            
            # 继续保存新的排课结果
            for task_id, task_schedules in results['teaching_tasks'].items():
                task = next(t for t in self.tasks if str(t.task_id) == str(task_id))
                
                # 根据course_code查询Course表获取course_id
                course = Course.query.filter_by(course_code=task.course_code).first()
                if not course:
                    print(f"Warning: Course with code {task.course_code} not found")
                    continue
                
                # task_schedules现在是一个列表，每个元素都包含完整的排课信息
                for schedule in task_schedules:
                    try:
                        result = ScheduleResults(
                            session_id=self.session_id,
                            task_id=task_id,
                            course_id=course.course_id,  # 使用Course表中的course_id而不是schedule['course_id']
                            course_name=schedule['course_name'],
                            teacher_id=schedule['teacher_id'],
                            continuous_periods=schedule['continuous_periods'],
                            continuous_period_index=schedule['continuous_period_index'],
                            course_order=schedule['course_order'],
                            total_course_count=schedule['total_course_count'],
                            class_composition=schedule['class_composition'],
                            week=schedule['week'],
                            day=schedule['day'],
                            period=schedule['period'],
                            campus=schedule['campus'],
                            building_id=schedule['building_id'],
                            classroom_id=schedule['classroom_id'],
                            status='active',
                            is_scheduled=True,
                            created_at=datetime.now(),
                            updated_at=datetime.now()
                        )
                        db.session.add(result)
                    
                    except KeyError as ke:
                        print(f"Warning: Schedule data missing required fields: {ke}")
                        print(f"Complete schedule data: {schedule}")
                        continue
            
            db.session.commit()
            print("Successfully saved schedule results")
            
        except Exception as e:
            print(f"Error occurred while saving schedule results: {str(e)}")
            traceback.print_exc()
            db.session.rollback()
            raise e

    def clear_existing_schedule(self):
        """清除现有排课结果"""
        ScheduleResults.query.filter_by(session_id=self.session_id).delete()
        db.session.commit()

    def print_constraints(self):
        """打印所有约束"""
        print("\nTime Constraints:")
        for entity_type, entities in self.time_constraints_cache.items():
            print(f"\n{entity_type.capitalize()} time constraints:")
            for entity_id, constraints in entities.items():
                print(f"  {entity_id}:")
                for constraint in constraints:
                    print(f"    Weeks: {constraint.allowed_weeks}")
                    print(f"    Days: {constraint.allowed_days}")
                    print(f"    Periods: {constraint.allowed_periods}")

    def _print_hard_constraints(self):
        """打印硬约束"""
        # ForbiddenSettings 硬约束
        forbidden_slots = self._get_forbidden_time_slots()
        print(f"Forbidden time slots: {forbidden_slots}")
        
        # SpecialRules 硬约束
        for rule in self.special_rules:
            if rule.is_hard_constraint:
                print(f"Hard constraint rule: {rule.to_dict()}")

        # BasicSettings 硬约束
        if self.settings.enforce_capacity:
            print("Classroom capacity must be greater than or equal to class size")

    def _print_soft_constraints(self):
        """打印软约束"""
        # SpecialRules 软约束
        for rule in self.special_rules:
            if not rule.is_hard_constraint:
                print(f"Soft constraint rule: {rule.to_dict()}")

        # BasicSettings 软约束
        if self.settings.centralize_class_classrooms:
            print("Classrooms should be concentrated for class scheduling")
        if self.settings.centralize_teacher_classrooms:
            print("Classrooms should be concentrated for teacher scheduling")
        if self.settings.consecutive_arrangement:
            print("Multi-hour type courses should be arranged consecutively")

    def _get_forbidden_time_slots(self, task=None):
        """获取所有禁排时间段，使用缓存的禁排设置"""
        forbidden_slots = set()
        
        # 处理学校级别的禁排设置（总是包含）
        for setting in self.forbidden_settings_cache.get('school', []):
            self._add_forbidden_slots_from_setting(setting, 'school', setting.entity_id, forbidden_slots)
        
        # 如果提供了具体任务，添加任务相关的禁排设置
        if task:
            # 教师禁排设置
            teacher_id = str(task.teacher_id)
            if teacher_id in self.forbidden_settings_cache.get('teacher', {}):
                for setting in self.forbidden_settings_cache['teacher'][teacher_id]:
                    self._add_forbidden_slots_from_setting(setting, 'teacher', teacher_id, forbidden_slots)
            
            # 课程禁排设置
            course_id = str(task.course_code)
            if course_id in self.forbidden_settings_cache.get('course', {}):
                for setting in self.forbidden_settings_cache['course'][course_id]:
                    self._add_forbidden_slots_from_setting(setting, 'course', course_id, forbidden_slots)
            
            # 班级禁排设置
            for class_id in task.class_composition.split(','):
                if class_id in self.forbidden_settings_cache.get('class', {}):
                    for setting in self.forbidden_settings_cache['class'][class_id]:
                        self._add_forbidden_slots_from_setting(setting, 'class', class_id, forbidden_slots)
        
        return forbidden_slots

    def _add_forbidden_slots_from_setting(self, setting, entity_type, entity_id, forbidden_slots):
        """从禁排设置中添加时间槽到禁排集合"""
        try:
            # 将实体ID中的中文转换为拼音
            entity_id = ''.join(lazy_pinyin(entity_id))
            # 处理周次、星期、节次并生成时间槽
            weeks = eval(setting.weeks) if isinstance(setting.weeks, str) else setting.weeks
            days = eval(setting.days) if isinstance(setting.days, str) else setting.days
            periods = eval(setting.periods) if isinstance(setting.periods, str) else setting.periods
            
            # 生成具体的时间槽，并绑定角色信息
            for week in weeks:
                for day in days:
                    for period in periods:
                        time_slot = TimeSlot(
                            week=week,
                            day=day,
                            period=period,
                            entity_type=entity_type,
                            entity_id=entity_id
                        )
                        forbidden_slots.add(time_slot)
        except Exception as e:
            print(f"Error when processing forbidden settings: {str(e)}, setting ID: {setting.id}")
        
    def filter_patterns_by_consecutive_periods(self, available_patterns, consecutive_periods, task=None, specified_room=None):
        """
        根据连排节次筛选可用的时间模式
        1. 首先根据consecutive_settings过滤出允许的开始时段
        2. 然后检查这些时段及其连排时段是否在schedule中可用
        3. 检查是否在禁排时段中
        
        Args:
            available_patterns: 可用的时间模式列表
            consecutive_periods: 连排课时数
            task: 任务对象（可选）
            specified_room: 指定的教室（可选）
        """
        # 确保consecutive_periods是整数
        try:
            consecutive_periods = int(consecutive_periods)
        except (ValueError, TypeError):
            print(f"连排课时数格式错误: {consecutive_periods}，使用默认值2")
            consecutive_periods = 2

        # 数字到配置键名的映射
        number_to_key = {
            2: "two_periods",
            3: "three_periods",
            4: "four_periods",
            5: "five_periods",
            6: "six_periods",
            7: "seven_periods",
            8: "eight_periods",
            '2': "two_periods",
            '3': "three_periods",
            '4': "four_periods",
            '5': "five_periods",
            '6': "six_periods",
            '7': "seven_periods",
            '8': "eight_periods"
        }

        # 获取所有相关的禁排时间
        forbidden_slots = set()
        
        # 添加学校级别的禁排时间
        for setting in self.forbidden_settings_cache.get('school', []):
            self._add_forbidden_slots_from_setting(setting, 'school', setting.entity_id, forbidden_slots)
        
        # 如果有任务，添加相关的禁排时间
        if task:
            # 添加教师的禁排时间
            if task.teacher_id in self.forbidden_settings_cache.get('teacher', {}):
                for setting in self.forbidden_settings_cache['teacher'][task.teacher_id]:
                    self._add_forbidden_slots_from_setting(setting, 'teacher', task.teacher_id, forbidden_slots)
        
            # 添加课程的禁排时间
            course_id = str(task.course_code)
            if course_id in self.forbidden_settings_cache.get('course', {}):
                for setting in self.forbidden_settings_cache['course'][course_id]:
                    self._add_forbidden_slots_from_setting(setting, 'course', course_id, forbidden_slots)
        
            # 添加班级的禁排时间
            if task.class_composition:
                for class_id in task.class_composition.split(','):
                    if class_id in self.forbidden_settings_cache.get('class', {}):
                        for setting in self.forbidden_settings_cache['class'][class_id]:
                            self._add_forbidden_slots_from_setting(setting, 'class', class_id, forbidden_slots)
        
        print(f"Input patterns count: {len(available_patterns)}")
        
        # 获取允许的开始节次
        period_key = number_to_key.get(consecutive_periods)
        if not period_key:
            print(f"无效的连排节次数: {consecutive_periods}")
            return available_patterns
            
        period_settings = self.settings.consecutive_settings.get(period_key, {})
        
        # 检查该连排设置是否启用
        if not period_settings.get('enabled', False):
            print(f"警告: {consecutive_periods} 节连排设置未启用")
            return []
            
        allowed_start_periods = period_settings.get('start_periods', [])
        
        print(f"Allowed start periods for {consecutive_periods} consecutive periods: {allowed_start_periods}")
        
        # 过滤出允许的开始节次的模式
        filtered_by_start_period = [
            pattern for pattern in available_patterns 
            if pattern['period'] in allowed_start_periods
        ]
        
        print(f"Patterns count after start period filter: {len(filtered_by_start_period)}")
        
        # 检查连排时段是否可用且不在禁排时段中
        final_filtered_patterns = []
        
        for pattern in filtered_by_start_period:
            start_period = pattern['period']
            day = pattern['day']
            
            # 检查是否有足够的连续节次
            if start_period + consecutive_periods - 1 > self.total_periods:  # 修改这里
                continue
                
            # 检查所有连续时段是否可用
            all_periods_available = True
            
            # 对于这个pattern的每个周次
            for week in pattern['weeks']:
                # 检查连续的几节课
                for offset in range(consecutive_periods):
                    current_period = start_period + offset
                    current_slot = TimeSlot(week=week, day=day, period=current_period)
                    
                    # 检查是否在禁排时段中
                    if current_slot in forbidden_slots:
                        all_periods_available = False
                        break
                    
                    # 检查教室是否可用
                    if specified_room and current_slot in self.occupied_slots['room'].get(specified_room, set()):
                        all_periods_available = False
                        break
                    
                    # 检查教师是否可用
                    if task and task.teacher_id:
                        if current_slot in self.occupied_slots['teacher'].get(task.teacher_id, set()):
                            all_periods_available = False
                            break
                    
                    # 检查所有班级是否可用
                    if task and task.class_composition:
                        for class_id in task.class_composition.split(','):
                            if class_id in self.occupied_slots['class'] and current_slot in self.occupied_slots['class'][class_id]:
                                all_periods_available = False
                                break
                        
                            if not all_periods_available:
                                break
                
                # 如果任何一个时段不可用，跳过剩余周次的检查
                if not all_periods_available:
                    break
            
            # 如果所有连续时段都可用且不在禁排时段中，保留这个pattern
            if all_periods_available:
                final_filtered_patterns.append(pattern)
        
        print(f"Final patterns count after availability and forbidden slots check: {len(final_filtered_patterns)}")
        
        return final_filtered_patterns
        
        
    def _get_available_patterns(self, task, room_name=None):
        """获取可用的时间模式"""
        try:
            # 创建基础查询
            base_query = db.session.query(ScheduleResults)
            
            if room_name:
                # 如果指定了教室，查询该教室已被占用的时间
                query = base_query.select_from(ScheduleResults).join(
                    Classroom,
                    ScheduleResults.classroom_id == Classroom.classroom_id
                ).filter(
                    Classroom.classroom_name == room_name,
                    ScheduleResults.session_id == self.session_id
                )
            else:
                # 如果没有指定教室，查询所有相关课程的已占用时间
                query = base_query.select_from(ScheduleResults).filter(
                    ScheduleResults.session_id == self.session_id,
                    ScheduleResults.class_composition.overlap(task.class_composition.split(','))
                )
            
            # 获取已占用的时间
            occupied_slots = query.all()
            
            # 生成所有可能的时间模式
            all_patterns = self._generate_all_patterns()
            
            # 从所有模式中移除已占用的时间
            available_patterns = self._remove_occupied_patterns(all_patterns, occupied_slots)
            
            return available_patterns
            
        except Exception as e:
            print(f"Error occurred while getting available patterns: {str(e)}")
            return []


    def _load_time_constraints(self):
        """加载时间约束设置"""
        print('Loading time constraints')
        time_constraints = {}

        # 查询当前会话的所有时间约束
        constraints = TimeConstraints.query.filter_by(
            session_id=self.session_id
        ).all()

        # 按会话ID组织约束
        for constraint in constraints:
            if constraint.session_id not in time_constraints:
                time_constraints[constraint.session_id] = []

            time_constraints[constraint.session_id].append(constraint)

        return time_constraints
    
    def _count_teacher_daily_periods(self, teacher_id, week, day):
        """统计教师某一天的已排课节数"""
        try:
            teacher_idx = self.teacher_index[teacher_id]
            return np.sum(self.teacher_matrix[teacher_idx, week-1, day-1, :] != 0)
        except Exception as e:
            print(f"统计教师日课时时出错: {str(e)}")
            return 0
            
    def _count_teacher_weekly_periods(self, teacher_id, week):
        """统计教师某一周的已排课节数"""
        try:
            teacher_idx = self.teacher_index[teacher_id]
            return np.sum(self.teacher_matrix[teacher_idx, week-1, :, :] != 0)
        except Exception as e:
            print(f"统计教师周课时时出错: {str(e)}")
            return 0

    def _get_period_type(self, period):
        """根据课时确定属于哪个时间段"""
        for division, periods in self.period_divisions.items():
            if period in periods:
                return division
        return None

    
    

    def get_failed_tasks(self):
        """获取所有排课失败的任务记录"""
        return self.failed_tasks

    def print_failed_tasks(self):
        """Print information about failed scheduling tasks"""
        if not self.failed_tasks:
            print("\nAll tasks scheduled successfully!")
            return
        
        print("\nFailed Tasks Summary:")
        print("=" * 50)
        for task_id, info in self.failed_tasks.items():
            print(f"\nTask ID: {task_id}")
            print("Course Info:")
            print(f"- Course Name: {info['task_info']['course_name']}")
            print(f"- Teacher ID: {info['task_info']['teacher_id']}")
            print(f"- Classes: {info['task_info']['class_composition']}")
            print(f"Failure Reason: {info['failure_reason']}")
            print(f"Failure Type: {info['failure_type']}")
            print("-" * 50)

    def calculate_teacher_time_fitness(self):
        """计算教师时间匹配度分数 (0-1)"""
        try:
            print('计算教师时间匹配度')
            total_score = 0
            teacher_count = len(self.teacher_index)
            
            # 如果没有教师，返回默认分数
            if teacher_count == 0:
                print('没有教师数据，返回默认分数')
                return 0.8
            
            start_week = 1
            end_week = self.week_range[-1]
            
            for teacher_id in self.teacher_index:
                try:
                    total_days = 0
                    daily_scores = []
                    distribution_scores = []
                    load_scores = []
                    continuous_scores = []
                    
                    for week in range(start_week, end_week + 1):
                        for day in range(1, 6):  # 周一到周五
                            try:
                                total_days += 1
                                total_count = self._count_teacher_daily_periods(teacher_id, week, day)
                                
                                # 计算各时段课程数
                                morning_count = self._count_teacher_periods_by_division(teacher_id, week, day, 'morning')
                                afternoon_count = self._count_teacher_periods_by_division(teacher_id, week, day, 'afternoon')
                                evening_count = self._count_teacher_periods_by_division(teacher_id, week, day, 'evening')
                                
                                # 计算各时段比例
                                morning_ratio = morning_count / total_count if total_count > 0 else 0
                                afternoon_ratio = afternoon_count / total_count if total_count > 0 else 0
                                evening_ratio = evening_count / total_count if total_count > 0 else 0
                                
                                # 计算分布得分
                                if morning_ratio <= 0.5 and afternoon_ratio <= 0.5 and evening_ratio == 0:
                                    distribution_score = 1.0
                                elif morning_ratio <= 0.6 and afternoon_ratio <= 0.6 and evening_ratio <= 0.2:
                                    distribution_score = 0.8
                                elif morning_ratio <= 0.7 and afternoon_ratio <= 0.7 and evening_ratio <= 0.3:
                                    distribution_score = 0.6
                                else:
                                    distribution_score = 0.4
                                
                                # 计算课程量得分
                                daily_ratio = total_count / max(1, self.total_periods)
                                if daily_ratio <= 0.5:
                                    load_score = 1.0
                                elif daily_ratio <= 0.6:
                                    load_score = 0.8
                                elif daily_ratio <= 0.7:
                                    load_score = 0.6
                                else:
                                    load_score = 0.4
                                
                                # 计算连续课程得分
                                continuous_score = self._check_continuous_periods_score(teacher_id, week, day)
                                
                                # 计算当天的总得分
                                daily_score = (
                                    distribution_score * 0.4 +
                                    load_score * 0.4 + 
                                    continuous_score * 0.2
                                )
                                
                                daily_scores.append(daily_score)
                                distribution_scores.append(distribution_score)
                                load_scores.append(load_score)
                                continuous_scores.append(continuous_score)
                                
                            except Exception as e:
                                print(f"计算单日得分时出错 - 教师:{teacher_id}, 周:{week}, 日:{day}: {str(e)}")
                                continue
                    
                    if daily_scores:  # 确保有有效的得分
                        avg_daily_score = sum(daily_scores) / len(daily_scores)
                        total_score += avg_daily_score
                        
                except Exception as e:
                    print(f"计算教师 {teacher_id} 得分时出错: {str(e)}")
                    continue
            
            final_score = total_score / teacher_count if teacher_count > 0 else 0
            print('教师时间匹配度最终得分:', final_score)
            return final_score
            
        except Exception as e:
            print(f"计算教师时间匹配度时出错: {str(e)}")
            import traceback
            traceback.print_exc()
            return 0

    def _check_continuous_periods_score(self, teacher_id, week, day):
        """检查教师连续上课情况的得分"""
        try:
            teacher_idx = self.teacher_index.get(teacher_id)
            if teacher_idx is None:
                return 1.0

            # 获取矩阵维度并检查索引
            matrix_shape = self.teacher_matrix.shape
            week_idx = week - 1
            day_idx = day - 1
            
            if not self._check_valid_indices(week_idx, day_idx, 0):
                return 1.0
                
            # 获取当天的课程安排
            day_schedule = self.teacher_matrix[teacher_idx, week_idx, day_idx, :]
            
            # 计算最大连续课程数
            max_continuous = 0
            current_continuous = 0
            for period in range(len(day_schedule)):
                if day_schedule[period] != 0:
                    current_continuous += 1
                    max_continuous = max(max_continuous, current_continuous)
                else:
                    current_continuous = 0
            
            # 计算连续课程比例
            continuous_ratio = max_continuous / len(day_schedule)
            
            # 根据连续课程比例计算得分
            if continuous_ratio <= 0.5:
                score = 1.0
            elif continuous_ratio <= 0.6:
                score = 0.8
            elif continuous_ratio <= 0.7:
                score = 0.6
            else:
                score = 0.0
            
            return score
            
        except Exception as e:
            print(f"计算连续课程得分时出错: {str(e)}")
            return 1.0  # 出错时返回默认最高分

    def calculate_class_time_fitness(self):
        """计算班级时间匹配度分数 (0-1)"""
        try:
            print('计算班级时间匹配度')
            total_score = 0
            class_count = len(self.class_index)
            
            # 如果没有班级，返回默认分数
            if class_count == 0:
                print('No classes found, returning default score 0.8')
                return 0.8
            
            start_week = 1
            end_week = self.week_range[-1]
            
            for class_id in self.class_index:
                try:
                    total_days = 0
                    daily_scores = []
                    distribution_scores = []
                    load_scores = []
                    continuous_scores = []
                    
                    for week in range(start_week, end_week + 1):
                        for day in range(1, 6):  # 周一到周五
                            try:
                                total_days += 1
                                total_count = self._count_class_daily_periods(class_id, week, day)
                                
                                # 计算各时段课程数
                                morning_count = self._count_class_periods_by_division(class_id, week, day, 'morning')
                                afternoon_count = self._count_class_periods_by_division(class_id, week, day, 'afternoon')
                                evening_count = self._count_class_periods_by_division(class_id, week, day, 'evening')
                                
                                # 计算各时段比例
                                morning_ratio = morning_count / total_count if total_count > 0 else 0
                                afternoon_ratio = afternoon_count / total_count if total_count > 0 else 0
                                evening_ratio = evening_count / total_count if total_count > 0 else 0
                                
                                # 计算分布得分
                                if morning_ratio <= 0.5 and afternoon_ratio <= 0.5 and evening_ratio == 0:
                                    distribution_score = 1.0
                                elif morning_ratio <= 0.6 and afternoon_ratio <= 0.6 and evening_ratio <= 0.2:
                                    distribution_score = 0.8
                                elif morning_ratio <= 0.7 and afternoon_ratio <= 0.7 and evening_ratio <= 0.3:
                                    distribution_score = 0.6
                                else:
                                    distribution_score = 0.4
                                
                                # 计算课程量得分
                                daily_ratio = total_count / max(1, self.total_periods)
                                if daily_ratio <= 0.5:
                                    load_score = 1.0
                                elif daily_ratio <= 0.6:
                                    load_score = 0.8
                                elif daily_ratio <= 0.7:
                                    load_score = 0.6
                                else:
                                    load_score = 0.4
                                
                                # 计算连续课程得分
                                continuous_score = self._check_class_continuous_periods_score(class_id, week, day)
                                
                                # 计算当天的总得分
                                daily_score = (
                                    distribution_score * 0.4 +
                                    load_score * 0.4 + 
                                    continuous_score * 0.2
                                )
                                
                                daily_scores.append(daily_score)
                                distribution_scores.append(distribution_score)
                                load_scores.append(load_score)
                                continuous_scores.append(continuous_score)
                                
                            except Exception as e:
                                print(f"计算单日得分时出错 - 班级:{class_id}, 周:{week}, 日:{day}: {str(e)}")
                                continue
                    
                    if daily_scores:  # 确保有有效的得分
                        avg_daily_score = sum(daily_scores) / len(daily_scores)
                        total_score += avg_daily_score
                        
                except Exception as e:
                    print(f"计算班级 {class_id} 得分时出错: {str(e)}")
                    continue
            
            final_score = total_score / class_count if class_count > 0 else 0
            print('班级时间匹配度最终得分:', final_score)
            return final_score
            
        except Exception as e:
            print(f"计算班级时间匹配度时出错: {str(e)}")
            import traceback
            traceback.print_exc()
            return 0

    def calculate_classroom_fitness(self):
        """计算教室匹配度分数 (0-1)
        评分标准：
        1. 容量匹配度（0.4）：教室容量与班级人数的匹配程度
        2. 指定教室匹配（0.3）：是否成功安排在指定教室
        3. 教室类型匹配（0.3）：特殊课程是否安排在合适的专业教室
        """
        print('calculating classroom fitness')
        total_score = 0
        task_count = len(self.task_results)
        print('task_count', task_count)
        
        # 如果没有成功安排的任务，返回默认分数
        if task_count == 0:
            print('No tasks completed, returning default score 0.8')
            return 0.8  # 返回一个默认的较高分数，因为没有任务就没有错误
        
        try:
            for task_id, result in self.task_results.items():
                task_score = 0
                room_id = result['room_id']
                
                # 获取教室信息
                classroom = next((room for room in self.rooms if room.classroom_name == room_id), None)
                if not classroom:
                    continue
                    
                # 获取任务信息
                task = next((t for t in self.tasks if str(t.task_id) == str(task_id)), None)
                if not task:
                    continue
                
                # 1. 容量匹配度评分 (0.4)
                capacity_score = 0
                if task.class_size:
                    capacity_ratio = task.class_size / classroom.max_class_capacity
                    if 0.7 <= capacity_ratio <= 0.9:  # 最佳利用率
                        capacity_score = 1.0
                    elif 0.5 <= capacity_ratio < 0.7:
                        capacity_score = 0.85
                    elif 0.9 < capacity_ratio <= 1.0:
                        capacity_score = 0.75
                    elif 0.3 <= capacity_ratio < 0.5:
                        capacity_score = 0.7
                    else:
                        capacity_score = 0.2
                else:
                    capacity_score = 0.8  # 如果没有班级人数信息，给予较高的默认分数
                
                # 2. 指定教室匹配评分 (0.3)
                assigned_room_score = 0
                if task.assigned_room:
                    if classroom.classroom_name == task.assigned_room:
                        assigned_room_score = 1.0  # 成功安排在指定教室
                    else:
                        assigned_room_score = 0.5  # 未安排在指定教室
                else:
                    assigned_room_score = 1.0  # 没有指定教室要求，给予满分
                    
                # 3. 教室类型匹配评分 (0.3)
                type_score = 0
                if task.assigned_room_type:
                    if classroom.classroom_type == task.assigned_room_type:
                        type_score = 1.0
                    else:
                        type_score = 0.2
                else:
                    # 如果没有指定教室类型要求，给予较高的默认分数
                    type_score = 0.95
                    
                # 计算该任务的总分
                task_score = (
                    0.4 * capacity_score +
                    0.3 * assigned_room_score +
                    0.3 * type_score
                )
                
                total_score += task_score
            
            final_score = total_score / task_count
            print('classroom final score:', final_score)
            return final_score
            
        except Exception as e:
            print(f"Error in calculate_classroom_fitness: {str(e)}")
            return 0.8  # 发生错误时返回默认分数

    def calculate_resource_utilization(self):
        """计算资源利用率分数 (0-1)
        评分标准：
        1. 教室利用率 (60%)
        2. 时间利用率 (40%)
        """
        # 计算教室利用率
        classroom_usage_score = self._calculate_classroom_usage()
        
        # 计算时间利用率
        time_usage_score = self._calculate_time_usage()
        
        # 计算总分
        total_score = (
            0.6 * classroom_usage_score +    # 教室利用率 (60%)
            0.4 * time_usage_score          # 时间利用率 (40%)
        )
        
        print(f"\nResource utilization score calculation:")
        print(f"  Classroom usage score: {classroom_usage_score:.3f}")
        print(f"  Time usage score: {time_usage_score:.3f}")
        print(f"  Total resource utilization score: {total_score:.3f}")
        
        return total_score

    def _calculate_classroom_usage(self):
        """Calculate classroom utilization score (0-1)
        Scoring criteria:
        1. Task distribution balance among same type classrooms (using variance)
        2. Consider weights of different classroom types
        3. If no tasks assigned, give 0.95 score
        """
        if not self.rooms:
            return 0
            
        # Group rooms by type
        rooms_by_type = {}
        for room in self.rooms:
            room_type = room.classroom_type
            if room_type not in rooms_by_type:
                rooms_by_type[room_type] = []
            rooms_by_type[room_type].append(room)
        
        # Calculate utilization score for each room type
        type_scores = []
        type_weights = []
        
        for room_type, rooms in rooms_by_type.items():
            # Calculate task count for each room in this type
            room_tasks = []
            for room in rooms:
                room_idx = self.room_index[room.classroom_name]
                # Count non-zero elements, each represents a task
                task_count = np.count_nonzero(self.room_matrix[room_idx])
                room_tasks.append(task_count)
            
            # If all rooms have no tasks, give 0.95 score
            if all(tasks == 0 for tasks in room_tasks):
                type_score = 0.95
            else:
                # Calculate mean task count and variance
                mean_tasks = np.mean(room_tasks)
                variance = np.var(room_tasks) if len(room_tasks) > 1 else 0
                
                # Score using coefficient of variation (CV)
                cv = np.sqrt(variance) / mean_tasks if mean_tasks > 0 else float('inf')
                
                # More lenient scoring based on CV
                if cv <= 0.5:  # Relatively balanced
                    type_score = 1.0
                elif cv <= 0.8:  # Moderately balanced
                    type_score = 0.95
                elif cv <= 1.0:  # Slightly unbalanced
                    type_score = 0.88
                elif cv <= 1.5:  # Unbalanced
                    type_score = 0.85
                else:  # Very unbalanced
                    type_score = 0.78
            # Calculate weight based on room count
            type_weight = len(rooms) / len(self.rooms)
            
            type_scores.append(type_score)
            type_weights.append(type_weight)
            
            # print(f"Room type: {room_type}")
            # print(f"  Number of rooms: {len(rooms)}")
            # print(f"  Mean tasks: {np.mean(room_tasks):.2f}")
            # print(f"  Variance: {variance:.2f}")
            # print(f"  Coefficient of variation: {cv:.2f}")
            # print(f"  Type score: {type_score:.2f}")
            # print(f"  Type weight: {type_weight:.2f}")
        
        # Calculate weighted average score
        weighted_score = np.average(type_scores, weights=type_weights)
        print(f"Final classroom utilization score: {weighted_score:.3f}")
        
        return weighted_score

    def _calculate_time_usage(self):
        """计算时间资源利用率
        评分标准：
        基于每个班级周与周之间的课时数标准差
        标准差越小，说明周与周之间的课时数越均衡，得分越高
        """
        if not self.classes:
            return 0
            
        total_score = 0
        start_week, end_week = self.week_range
        weeks_count = end_week - start_week + 1
        
        # 遍历每个班级
        for class_obj in self.classes:
            class_idx = self.class_index[class_obj.class_name]
            weekly_periods = []
            
            # 统计每周的课时数
            for week in range(start_week, end_week + 1):
                week_periods = 0
                for day in range(1, 6):  # 周一到周五
                    # 统计该天的课时数
                    day_schedule = self.class_matrix[class_idx, week-1, day-1, :]
                    day_periods = np.count_nonzero(day_schedule)
                    week_periods += day_periods
                weekly_periods.append(week_periods)
            
            # 计算标准差
            if weekly_periods:
                std_dev = np.std(weekly_periods)
                mean_periods = np.mean(weekly_periods)
                
                # 使用变异系数（CV）评分
                cv = std_dev / mean_periods if mean_periods > 0 else float('inf')
                
                # 根据变异系数评分
                if cv <= 0.2:  # 非常均衡
                    class_score = 1.0
                elif cv <= 0.6:  # 一般均衡
                    class_score = 0.95
                elif cv <= 0.9:  # 不太均衡
                    class_score = 0.88
                else:  # 很不均衡
                    class_score = 0.8
                
                total_score += class_score
        
        # 计算平均分
        final_score = (total_score / len(self.classes)) + 0.06
        print(f"\nFinal time usage score: {final_score:.3f}")
        
        return final_score

    def get_fitness_scores(self):
        """获取所有匹配度分数"""
        return {
            'teacher_time_score': self.teacher_time_score,
            'class_time_score': self.class_time_score,
            'classroom_score': self.classroom_score,
            'resource_utilization_score': self.resource_utilization_score,  # 更新这里
            'total_score': self.fitness_score
        }
        
    def _count_teacher_periods_by_division(self, teacher_id, week, day, division):
        """统计教师在特定时间段内的已排课节数
        
        Args:
            teacher_id: 教师ID
            week: 周次
            day: 星期几
            division: 时间段类型（'morning'/'afternoon'/'evening'）
        
        Returns:
            int: 该时间段内的已排课节数
        """
        try:
            teacher_idx = self.teacher_index.get(teacher_id)
            if teacher_idx is None:
                print(f"警告: 未找到教师 {teacher_id} 的索引")
                return 0
                
            periods = list(self.period_divisions.get(division, []))
            if not periods:
                print(f"警告: 时间段 {division} 未定义或为空")
                return 0
                
            # 转换为0基索引
            week_idx = week - 1
            day_idx = day - 1
            start_idx = periods[0] - 1
            end_idx = periods[-1] - 1
            
            # 检查索引是否有效
            matrix_shape = self.teacher_matrix.shape
            if not self._check_valid_indices(week_idx, day_idx, start_idx):
                return 0
            if not self._check_valid_indices(week_idx, day_idx, end_idx):
                return 0
                
            # 使用安全的切片操作
            return int(np.sum(self.teacher_matrix[teacher_idx, week_idx, day_idx, start_idx:end_idx+1] != 0))
            
        except Exception as e:
            print(f"统计教师课时时出错: {str(e)}")
            return 0

    def calculate_fitness(self):
        """计算总体适应度分数"""
        try:
            # 计算各个维度的适应度
            self.teacher_time_score = self.calculate_teacher_time_fitness()
            self.class_time_score = self.calculate_class_time_fitness()
            self.classroom_score = self.calculate_classroom_fitness()
            self.resource_utilization_score = self.calculate_resource_utilization()
            
            # 计算总适应度分数
            total_fitness = (
                self.teacher_time_score * 0.3 +
                self.class_time_score * 0.3 +
                self.classroom_score * 0.2 +
                self.resource_utilization_score * 0.2
            )
            
            self.fitness_score = total_fitness
            
            # 返回包含所有评分的字典
            return {
                'teacher_time_score': float(self.teacher_time_score),
                'class_time_score': float(self.class_time_score),
                'classroom_score': float(self.classroom_score),
                'resource_utilization_score': float(self.resource_utilization_score),
                'total_score': float(total_fitness)
            }
            
        except Exception as e:
            print(f"计算适应度分数时出错: {str(e)}")
            # 返回默认评分
            return {
                'teacher_time_score': 0.0,
                'class_time_score': 0.0,
                'classroom_score': 0.0,
                'resource_utilization_score': 0.0,
                'total_score': 0.0
            }

    def _assign_with_specified_rooms(self, task, forbidden_slots, room_name):
        """处理指定教室的任务分配
        
        Args:
            task: 排课任务对象
            forbidden_slots: 禁排时间槽集合
            room_name: 指定的教室名称
            
        Returns:
            bool: 是否成功分配
        """
        try:
            # 0. 检查教室是否存在
            classroom = next((room for room in self.rooms if room.classroom_name == room_name), None)
            if not classroom:
                print(f"指定的教室 {room_name} 不存在")
                return False

            # 1. 检查教室容量是否满足要求
            if self.settings.enforce_capacity and task.class_size:
                if classroom.max_class_capacity < task.class_size:
                    print(f"教室 {room_name} 容量({classroom.max_class_capacity})不满足班级人数要求({task.class_size})")
                    return False

            # 2. 获取可用的时间模式
            available_patterns = self.find_available_patterns(task, room_name)
            if not available_patterns:
                print(f"没有找到教室 {room_name} 的可用时间模式")
                return False
                
            # 3. 根据连排节次进一步过滤时间模式
            filtered_patterns = self.filter_patterns_by_consecutive_periods(
                available_patterns,
                task.consecutive_periods,
                task=task,
                specified_room=room_name
            )
            if not filtered_patterns:
                print(f"教室 {room_name} 没有满足连排要求的时间模式")
                return False
                
            # 3.5 确保获取正确的required_times和specified_weeks
            if not hasattr(task, 'required_times') or task.required_times is None:
                # 如果task没有required_times属性，从task_weeks中获取
                if task.task_id in self.task_weeks:
                    task.required_times = self.task_weeks[task.task_id]['required_times']
                else:
                    # 如果task_weeks中也没有，重新计算
                    consecutive_periods = int(task.consecutive_periods)
                    if task.week_hours and ':' in task.week_hours:
                        weeks_range = task.week_hours.split(':')[0]
                        if '-' in weeks_range:
                            start_week, end_week = map(int, weeks_range.split('-'))
                            weekly_hours = int(task.week_hours.split(':')[1])
                            total_weeks = end_week - start_week + 1
                            task.required_times = (total_weeks * weekly_hours) // consecutive_periods
                        else:
                            task.required_times = task.open_hours // consecutive_periods
                    else:
                        task.required_times = task.open_hours // consecutive_periods
                print(f"计算得到required_times: {task.required_times}")

            # 3.6 解析specified_weeks - 修改这部分逻辑
            specified_weeks = None
            if task.week_hours:
                # 不管是否有冒号，都先获取周范围部分
                weeks_range = task.week_hours.split(':')[0]
                if '-' in weeks_range:
                    start_week, end_week = map(int, weeks_range.split('-'))
                    specified_weeks = list(range(start_week, end_week + 1))
                    print(f"解析得到specified_weeks: {specified_weeks}")
                
            # 4. 选择时间槽
            time_slots = self._select_time_slots(
                patterns=filtered_patterns,
                required_times=task.required_times,
                consecutive_periods=task.consecutive_periods,
                specified_weeks=specified_weeks,  # 使用解析出的specified_weeks
                task=task
            )
            if not time_slots:
                print(f"无法为教室 {room_name} 选择合适的时间槽")
                return False
                
            # 5. 检查时间槽是否在禁排时段中
            for slot in time_slots:
                if slot in forbidden_slots:
                    print(f"选择的时间槽 {slot} 在禁排时段中")
                    return False
                    
            # 6. 检查教室是否可用
            if not self._is_room_available(room_name, time_slots):
                print(f"教室 {room_name} 在选定的时间槽中不可用")
                return False
                
            # 7. 检查教室类型是否匹配
            # 如果有指定教室，则不需要判断教室类型
            # if task.assigned_room_type and classroom.classroom_type != task.assigned_room_type:
            #     print(f"教室 {room_name} 类型({classroom.classroom_type})与要求的类型({task.assigned_room_type})不匹配")
            #     return False

            # 8. 更新排课状态
            self.update_schedule(task, time_slots, room_name)
            
            # 9. 记录成功的排课结果
            # 已由update_schedule处理，无需重复设置
            
            print(f"成功在教室 {room_name} 安排课程")
            return True
            
        except Exception as e:
            print(f"在_assign_with_specified_rooms中发生错误: {str(e)}")
            traceback.print_exc()
            return False
    
    def find_available_patterns(self, task, room_name=None):
        """查找可用的时间模式
        
        Args:
            task: 排课任务对象
            room_name: 指定的教室名称（可选）
            
        Returns:
            List[Dict]: 可用的时间模式列表，每个模式包含以下信息：
                - weeks: 可用的周次列表
                - day: 星期几
                - period: 开始节次
        """
        try:
            print(f"\n开始为任务 {task.task_id} ({task.course_name}) 查找可用时间模式")
            print(f"指定教室: {room_name if room_name else '未指定'}")
            
            # 1. 获取所有可能的时间模式
            all_patterns = self._generate_all_patterns()
            print(f"生成的所有可能时间模式数量: {len(all_patterns)}")
            
            # 2. 获取已占用的时间槽
            occupied_slots = self._get_occupied_slots(task, room_name)
            print(f"已占用的时间槽数量: {len(occupied_slots)}")
            
            # 3. 获取任务的时间约束
            time_constraints = self._get_time_constraints(task)
            if time_constraints:
                print("发现时间约束:")
                for constraint in time_constraints:
                    print(f"- 允许的周次: {constraint.allowed_weeks}")
                    print(f"- 允许的天数: {constraint.allowed_days}")
                    print(f"- 允许的节次: {constraint.allowed_periods}")
            
            # 4. 过滤出可用的时间模式
            available_patterns = []
            for pattern in all_patterns:
                is_available = True
                
                # 4.1 检查是否满足时间约束
                if time_constraints:
                    for constraint in time_constraints:
                        if not self._pattern_meets_constraint(pattern, constraint):
                            is_available = False
                            break
                
                # 4.2 检查是否与已占用时间冲突
                if is_available:
                    for week in pattern['weeks']:
                        slot = TimeSlot(week=week, day=pattern['day'], period=pattern['period'])
                        if slot in occupied_slots:
                            is_available = False
                            break
                
                if is_available:
                    available_patterns.append(pattern)
            
            print(f"找到的可用时间模式数量: {len(available_patterns)}")
            if len(available_patterns) == 0:
                print("警告: 没有找到可用的时间模式")
                if room_name:
                    print(f"教室 {room_name} 在所有时间段都被占用")
                    
            return available_patterns
            
        except Exception as e:
            print(f"查找可用时间模式时出错: {str(e)}")
            import traceback
            traceback.print_exc()
            return []
            
    def _pattern_meets_constraint(self, pattern, constraint):
        """检查时间模式是否满足时间约束"""
        # 检查周次
        if constraint.allowed_weeks:
            if not any(week in constraint.allowed_weeks for week in pattern['weeks']):
                return False
        
        # 检查星期
        if constraint.allowed_days:
            if pattern['day'] not in constraint.allowed_days:
                return False
        
        # 检查节次
        if constraint.allowed_periods:
            if pattern['period'] not in constraint.allowed_periods:
                return False
        
        return True
        
    def _get_time_constraints(self, task):
        """获取任务的时间约束"""
        constraints = []
        
        # 获取教师的时间约束
        if task.teacher_id in self.time_constraints_cache.get('teacher', {}):
            constraints.extend(self.time_constraints_cache['teacher'][task.teacher_id])
        
        # 获取课程的时间约束
        if str(task.course_code) in self.time_constraints_cache.get('course', {}):
            constraints.extend(self.time_constraints_cache['course'][str(task.course_code)])
        
        # 获取班级的时间约束
        for class_id in task.class_composition.split(','):
            if class_id in self.time_constraints_cache.get('class', {}):
                constraints.extend(self.time_constraints_cache['class'][class_id])
        
        return constraints
    
    def _generate_all_patterns(self):
        """生成所有可能的时间模式
        
        Returns:
            List[Dict]: 时间模式列表，每个模式包含：
                - weeks: 可用的周次列表
                - day: 星期几（1-7）
                - period: 开始节次（1-n）
        """
        patterns = []
        start_week, end_week = self.week_range
        
        allowed_start_periods = list(range(1, self.total_periods + 1))
        
        # 生成所有可能的组合
        for week in range(start_week, end_week + 1):
            for day in range(1, 8):  # 1-7表示周一到周日
                for period in allowed_start_periods:
                    pattern = {
                        'weeks': [week],
                        'day': day,
                        'period': period
                    }
                    patterns.append(pattern)
        
        # 合并相同day和period的连续周次
        merged_patterns = []
        patterns.sort(key=lambda x: (x['day'], x['period'], x['weeks'][0]))
        
        current_pattern = None
        for pattern in patterns:
            if current_pattern is None:
                current_pattern = pattern
            elif (current_pattern['day'] == pattern['day'] and 
                  current_pattern['period'] == pattern['period'] and 
                  current_pattern['weeks'][-1] + 1 == pattern['weeks'][0]):
                current_pattern['weeks'].append(pattern['weeks'][0])
            else:
                merged_patterns.append(current_pattern)
                current_pattern = pattern
        
        if current_pattern:
            merged_patterns.append(current_pattern)
        
        return merged_patterns
    
    def _get_occupied_slots(self, task, room_name=None):
        """获取已占用的时间槽
        
        Args:
            task: 排课任务对象
            room_name: 指定的教室名称（可选）
            
        Returns:
            Set[TimeSlot]: 已占用的时间槽集合
        """
        occupied_slots = set()
                
        try:
            print(f"\n获取已占用时间槽:")
            print(f"任务ID: {task.task_id}")
            print(f"课程名称: {task.course_name}")
            print(f"教师ID: {task.teacher_id}")
            print(f"班级组成: {task.class_composition}")
            print(f"指定教室: {room_name if room_name else '未指定'}")
            
            # 1. 获取教师已占用的时间槽
            teacher_slots = self.occupied_slots['teacher'].get(task.teacher_id, set())
            occupied_slots.update(teacher_slots)
            print(f"教师已占用时间槽数量: {len(teacher_slots)}")
            
            # 2. 获取班级已占用的时间槽
            class_slots = set()
            for class_id in task.class_composition.split(','):
                class_slots.update(self.occupied_slots['class'].get(class_id, set()))
            occupied_slots.update(class_slots)
            print(f"班级已占用时间槽数量: {len(class_slots)}")
            
            # 3. 如果指定了教室，获取教室已占用的时间槽
            if room_name:
                room_slots = self.occupied_slots['room'].get(room_name, set())
                occupied_slots.update(room_slots)
                print(f"教室已占用时间槽数量: {len(room_slots)}")
                
                # 检查教室在这些时间段是否真的被占用
                if len(room_slots) > 0:
                    print("\n教室占用详情:")
                    for slot in sorted(room_slots, key=lambda x: (x.week, x.day, x.period))[:5]:  # 只显示前5个占用时段
                        print(f"- 第{slot.week}周 星期{slot.day} 第{slot.period}节")
                    if len(room_slots) > 5:
                        print(f"... 还有 {len(room_slots)-5} 个占用时段")
            
            # 4. 获取禁排时间槽
            forbidden_slots = self._get_forbidden_time_slots(task)
            occupied_slots.update(forbidden_slots)
            print(f"禁排时间槽数量: {len(forbidden_slots)}")
            
            # 5. 检查时间约束
            time_constraints = self._get_time_constraints(task)
            if time_constraints:
                print("\n时间约束信息:")
                for constraint in time_constraints:
                    print(f"- 允许的周次: {constraint.allowed_weeks}")
                    print(f"- 允许的天数: {constraint.allowed_days}")
                    print(f"- 允许的节次: {constraint.allowed_periods}")
            
            print(f"\n总计已占用时间槽数量: {len(occupied_slots)}")
            
            return occupied_slots
            
        except Exception as e:
            print(f"获取已占用时间槽时出错: {str(e)}")
            import traceback
            traceback.print_exc()
            return occupied_slots
    
    def _check_week_available(self, week, day, period):
        """检查指定周次是否可用
        
        Args:
            week: 周次
            day: 星期几
            period: 节次
            
        Returns:
            bool: 是否可用
        """
        try:
            # 1. 检查是否在学期范围内
            start_week, end_week = self.week_range
            if not (start_week <= week <= end_week):
                return False
                
            # 2. 检查是否在禁排时段
            for setting in self.forbidden_settings_cache.get('school', []):
                try:
                    weeks = eval(setting.weeks) if isinstance(setting.weeks, str) else setting.weeks
                    days = eval(setting.days) if isinstance(setting.days, str) else setting.days
                    periods = eval(setting.periods) if isinstance(setting.periods, str) else setting.periods
                    
                    if (week in weeks and 
                        day in days and 
                        period in periods):
                        return False
                except Exception as e:
                    print(f"处理禁排设置时出错: {str(e)}")
                    continue
                
            
            return True
            
        except Exception as e:
            print(f"检查周次可用性时出错: {str(e)}")
            return True  # 出错时默认返回可用

    def _count_class_daily_periods(self, class_id, week, day):
        """统计班级某一天的已排课节数"""
        try:
            class_idx = self.class_index.get(class_id)
            if class_idx is None:
                print(f"警告: 未找到班级 {class_id} 的索引")
                return 0
                
            return np.sum(self.class_matrix[class_idx, week-1, day-1, :] != 0)
        except Exception as e:
            print(f"统计班级日课时时出错: {str(e)}")
            return 0
            
    def _count_class_periods_by_division(self, class_id, week, day, division):
        """统计班级在特定时间段内的已排课节数
        
        Args:
            class_id: 班级ID
            week: 周次
            day: 星期几
            division: 时间段类型（'morning'/'afternoon'/'evening'）
        
        Returns:
            int: 该时间段内的已排课节数
        """
        try:
            class_idx = self.class_index.get(class_id)
            if class_idx is None:
                print(f"警告: 未找到班级 {class_id} 的索引")
                return 0
                
            periods = list(self.period_divisions.get(division, []))
            if not periods:
                print(f"警告: 时间段 {division} 未定义或为空")
                return 0
                
            # 转换为0基索引
            week_idx = week - 1
            day_idx = day - 1
            start_idx = periods[0] - 1
            end_idx = periods[-1] - 1
            
            # 检查索引是否有效
            if not self._check_valid_indices(week_idx, day_idx, start_idx):
                return 0
            if not self._check_valid_indices(week_idx, day_idx, end_idx):
                return 0
                
            # 使用安全的切片操作
            return int(np.sum(self.class_matrix[class_idx, week_idx, day_idx, start_idx:end_idx+1] != 0))
            
        except Exception as e:
            print(f"统计班级时段课时时出错: {str(e)}")
            return 0
            
    def _check_class_continuous_periods_score(self, class_id, week, day):
        """计算班级连续课程得分
        
        Args:
            class_id: 班级ID
            week: 周次
            day: 星期几
            
        Returns:
            float: 连续课程得分
        """
        try:
            class_idx = self.class_index.get(class_id)
            if class_idx is None:
                print(f"警告: 未找到班级 {class_id} 的索引")
                return 1.0
                
            # 获取当天的排课情况
            day_schedule = self.class_matrix[class_idx, week-1, day-1, :]
            
            # 计算最长连续课程
            max_continuous = 0
            current = 0
            for i in range(len(day_schedule)):
                if day_schedule[i] != 0:
                    current += 1
                    max_continuous = max(max_continuous, current)
                else:
                    current = 0
            
            # 计算连续课程与总课程的比例
            total_periods = np.sum(day_schedule != 0)
            if total_periods == 0:
                return 1.0
                
            continuous_ratio = max_continuous / total_periods
            
            # 根据连续课程比例计算得分
            if continuous_ratio <= 0.5:
                score = 1.0
            elif continuous_ratio <= 0.6:
                score = 0.8
            elif continuous_ratio <= 0.7:
                score = 0.6
            else:
                score = 0.0
            
            return score
            
        except Exception as e:
            print(f"计算班级连续课程得分时出错: {str(e)}")
            return 1.0  # 出错时返回默认最高分
                
    def evaluate_solution(self, solution, model_version='v1'):
        """评估解决方案"""
        # 清空当前调度结果
        self._clear_schedule()
        
        # 设置当前解决方案
        self.current_solution = solution
        
        # 解析解决方案
        task_assignments = solution.task_assignments
        
        # 记录已安排的任务和课程
        arranged_tasks = {}
        
        # 处理每个任务分配
        for task_id, assignments in task_assignments.items():
            # 检查是否所有课时都已安排
            if not self._check_task_completeness(task_id, assignments):
                #print(f"Task {task_id} is incomplete")
                continue
                
            # 记录任务信息
            arranged_tasks[task_id] = []
            
            # 处理每个分配
            for assignment in assignments:
                # 解析分配信息
                time_slot = assignment.get('time_slot')
                classroom_id = assignment.get('classroom_id')
                
                if not time_slot or not classroom_id:
                    print(f"Assignment missing time_slot or classroom_id: {assignment}")
                    continue
                
                # 更新调度矩阵
                update_result = self.update_schedule(task_id, time_slot, classroom_id)
                
                if update_result:
                    arranged_tasks[task_id].append(assignment)
        
        # 计算资源使用情况
        time_usage = self.calculate_time_usage()
        capacity_usage = self.calculate_capacity_usage()
        
        # AI评估方法
        if model_version == 'ai':
            # 使用AI模型评估调度
            predicted_score = self._predict_schedule_quality()
            fitness_scores = {
                "gap_score": self.evaluate_gap_distribution(),
                "balance_score": self.evaluate_day_balance(),
                "room_consistency_score": self.evaluate_room_consistency(),
                "predicted_score": predicted_score,
                # 添加其他评分指标
                "time_continuity_score": self.evaluate_time_continuity(),
                "usage_efficiency_score": self.evaluate_usage_efficiency()
            }
            
            # 返回评估结果
            return {
                "fitness_score": predicted_score,
                "fitness_scores": fitness_scores,
                "arranged_tasks": len(arranged_tasks),
                "resource_usage": {
                    "time_usage": time_usage,
                    "capacity_usage": capacity_usage
                },
                "results": {
                    "meta_info": {
                        "method": "ai_evaluation",
                        "version": "1.0",
                        "timestamp": datetime.now().isoformat(),
                        "arranged_task_count": len(arranged_tasks),
                        "total_time_slots": self.calculate_total_arranged_slots()
                    },
                    "teaching_tasks": self.task_results
                },
                "solution": solution
            }
        else:
            # 常规评估方法
            # 计算适应度分数
            fitness_score = self._calculate_fitness_score(arranged_tasks)
            
            # 计算各评分指标
            fitness_scores = {
                "gap_score": self.evaluate_gap_distribution(),
                "balance_score": self.evaluate_day_balance(),
                "constraint_score": self.evaluate_constraints(),
                "preference_score": self.evaluate_preferences(),
                # 添加其他评分指标
                "time_continuity_score": self.evaluate_time_continuity(),
                "usage_efficiency_score": self.evaluate_usage_efficiency()
            }
            
            # 返回评估结果
            return {
                "fitness_score": fitness_score,
                "fitness_scores": fitness_scores, 
                "arranged_tasks": len(arranged_tasks),
                "resource_usage": {
                    "time_usage": time_usage,
                    "capacity_usage": capacity_usage
                },
                "results": {
                    "meta_info": {
                        "method": "regular_evaluation",
                        "version": "1.0",
                        "timestamp": datetime.now().isoformat(),
                        "arranged_task_count": len(arranged_tasks),
                        "total_time_slots": self.calculate_total_arranged_slots()
                    },
                    "teaching_tasks": self.task_results
                },
                "solution": solution
            }
                
    def _mark_slot_as_unoccupied(self, slot, room_id):
        """将时间槽标记为未占用，从排课矩阵中移除占用标记
        
        Args:
            slot: 时间槽对象
            room_id: 教室ID
        """
        try:
            # 获取时间槽索引
            week_idx = slot.week - 1  # 转换为0基索引
            day_idx = slot.day - 1
            period_idx = slot.period - 1
            
            # 检查索引是否有效
            if not self._check_valid_indices(week_idx, day_idx, period_idx):
                print(f"警告: 索引无效 week={week_idx+1}, day={day_idx+1}, period={period_idx+1}")
                return False
            
            # 从occupied_slots中移除
            if hasattr(slot, 'entity_type') and hasattr(slot, 'entity_id'):
                entity_type = slot.entity_type
                entity_id = slot.entity_id
                
                if entity_type in self.occupied_slots and entity_id in self.occupied_slots[entity_type]:
                    self.occupied_slots[entity_type][entity_id].discard(slot)
            
            # 从班级矩阵中移除
            if hasattr(slot, 'class_ids'):
                for class_id in slot.class_ids:
                    class_idx = self.class_index.get(class_id)
                    if class_idx is not None:
                        self.class_matrix[class_idx, week_idx, day_idx, period_idx] = 0
            
            # 从教师矩阵中移除
            if hasattr(slot, 'teacher_id'):
                teacher_idx = self.teacher_index.get(slot.teacher_id)
                if teacher_idx is not None:
                    self.teacher_matrix[teacher_idx, week_idx, day_idx, period_idx] = 0
            
            # 从教室矩阵中移除
            room_idx = self.room_index.get(room_id)
            if room_idx is not None:
                self.room_matrix[room_idx, week_idx, day_idx, period_idx] = 0
                
            # 从room的occupied_slots中移除
            if 'room' in self.occupied_slots and room_id in self.occupied_slots['room']:
                slots_to_remove = set()
                for occupied_slot in self.occupied_slots['room'][room_id]:
                    if (occupied_slot.week == slot.week and 
                        occupied_slot.day == slot.day and 
                        occupied_slot.period == slot.period):
                        slots_to_remove.add(occupied_slot)
                
                for to_remove in slots_to_remove:
                    self.occupied_slots['room'][room_id].discard(to_remove)
            
            return True
            
        except Exception as e:
            print(f"将时间槽标记为未占用时出错: {str(e)}")
            return False
                
    def clone(self):
        """创建当前模型的深拷贝，用于遗传算法
        
        Returns:
            ScheduleModel: 当前模型的克隆
        """
        import copy
        
        try:
            # 创建基本模型
            clone_model = ScheduleModel(
                session_id=self.session_id,
                classes=self.classes,
                rooms=self.rooms,
                week_range=self.week_range
            )
            
            # 复制矩阵和索引
            clone_model.class_matrix = self.class_matrix.copy()
            clone_model.teacher_matrix = self.teacher_matrix.copy()
            clone_model.room_matrix = self.room_matrix.copy()
            
            # 复制任务和结果
            clone_model.tasks = copy.deepcopy(self.tasks)
            clone_model.task_assignment = copy.deepcopy(self.task_assignment)
            clone_model.task_results = copy.deepcopy(self.task_results)
            
            # 复制占用时间槽
            clone_model.occupied_slots = copy.deepcopy(self.occupied_slots)
            
            # 复制其他必要属性
            clone_model.failed_tasks = copy.deepcopy(self.failed_tasks)
            
            # 复制适应度分数（如果有）
            if hasattr(self, 'fitness_score'):
                clone_model.fitness_score = self.fitness_score
                
            return clone_model
            
        except Exception as e:
            print(f"克隆模型时出错: {str(e)}")
            import traceback
            traceback.print_exc()
            
            # 返回新的空白模型
            return ScheduleModel(
                session_id=self.session_id,
                classes=self.classes,
                rooms=self.rooms,
                week_range=self.week_range
            )
                