import numpy as np
from tensorflow.keras.models import Sequential, Model
from tensorflow.keras.layers import LSTM, Dense, Input, Concatenate, Attention, Flatten, GlobalAveragePooling1D
from tensorflow.keras.optimizers import Adam

class RoomSelectionLSTM:
    def __init__(self):
        self.model = self._build_model()
        
    def _build_model(self):
        """构建教室选择的LSTM模型"""
        # 教室特征输入
        room_input = Input(shape=(None, 3), name='room_input')  # [num_rooms, room_features]
        
        # 任务特征输入
        task_input = Input(shape=(5,), name='task_input')  # [task_features]
        
        # LSTM处理教室特征
        room_lstm = LSTM(32, return_sequences=True)(room_input)
        
        # 使用相同的输入作为query和value
        room_attention = Attention()([room_lstm, room_lstm])
        
        # 全局平均池化替代展平
        room_pool = GlobalAveragePooling1D()(room_attention)
        
        # 特征融合
        merged = Concatenate()([room_pool, task_input])
        
        # 输出层
        output = Dense(1, activation='sigmoid')(merged)
        
        model = Model(inputs=[room_input, task_input], outputs=output)
        model.compile(optimizer=Adam(), loss='binary_crossentropy')
        
        return model
        
    def prepare_room_features(self, room, task, schedule_model):
        """准备教室特征
        
        Args:
            room: 教室对象
            task: 任务对象
            schedule_model: 排课模型对象
            
        Returns:
            list: 教室特征列表 [可用时间槽比例, 容量匹配度, 是否是学生用过的教室]
        """
        try:
            # 1. 计算可用时间槽比例
            start_week, end_week = schedule_model.week_range
            total_time_slots = (end_week - start_week + 1) * 5 * schedule_model.total_periods
            
            room_idx = schedule_model.room_index.get(room.classroom_name)
            if room_idx is not None:
                occupied_slots = np.count_nonzero(schedule_model.room_matrix[room_idx])
                # 计算任务所需的时间槽数
                required_slots = task.open_hours
                if task.consecutive_periods:
                    required_slots = required_slots * int(task.consecutive_periods)
                # 计算可用时间槽比例
                available_slots = total_time_slots - occupied_slots
                available_ratio = min(available_slots / required_slots, 1.0) if required_slots > 0 else 1.0
            else:
                available_ratio = 1.0
            
            # 2. 计算容量匹配度
            if task.class_size and room.max_class_capacity:
                capacity_ratio = task.class_size / room.max_class_capacity
                if 0.7 <= capacity_ratio <= 0.9:
                    capacity_match = 1.0
                elif 0.5 <= capacity_ratio < 0.7:
                    capacity_match = 0.8
                elif 0.9 < capacity_ratio <= 1.0:
                    capacity_match = 0.6
                else:
                    capacity_match = 0.4
            else:
                capacity_match = 0.8
            
            # 3. 检查是否是学生用过的教室
            is_used_by_students = 0.0
            if schedule_model.settings.centralize_class_classrooms:
                used_rooms = schedule_model._get_class_used_rooms(task.class_composition.split(','))
                if any(r.classroom_id == room.classroom_id for r in used_rooms):
                    is_used_by_students = 1.0
            
            return [
                available_ratio,      # 可用时间槽比例
                capacity_match,       # 容量匹配度
                is_used_by_students,  # 是否是学生用过的教室
            ]
            
        except Exception as e:
            print(f"准备教室特征时出错: {str(e)}")
            return [0.5, 0.5, 0.0]  # 返回默认值
        
    def prepare_task_features(self, task):
        """准备任务特征
        
        Args:
            task: 任务对象
            
        Returns:
            list: 任务特征列表
        """
        try:
            # 1. 课程性质编码
            course_nature_code = self._encode_course_nature(task.course_nature) if task.course_nature else 0.5
            
            # 2. 学生人数归一化
            student_count = task.class_size / 200 if task.class_size else 0.5
            
            # 3. 连排节次归一化
            consecutive_periods = int(task.consecutive_periods) / 8 if task.consecutive_periods else 0.25
            
            # 4. 计算周课时
            weekly_hours = 0
            if task.week_hours and ':' in task.week_hours:
                try:
                    weekly_hours = float(task.week_hours.split(':')[1]) / 8
                except:
                    weekly_hours = 0.25
            else:
                weekly_hours = task.open_hours / (40 * 8)  # 假设最大40周，每周8节课
                
            # 5. 优先级归一化
            priority = task.priority / 10 if task.priority else 0.5
            
            return [
                course_nature_code,  # 课程性质编码
                student_count,       # 归一化学生数
                consecutive_periods, # 归一化连排节次
                weekly_hours,       # 归一化周课时
                priority            # 归一化优先级
            ]
            
        except Exception as e:
            print(f"准备任务特征时出错: {str(e)}")
            return [0.5, 0.5, 0.25, 0.25, 0.5]  # 返回默认值
        
    def _encode_course_nature(self, course_nature):
        """将课程性质编码为数值
        
        Args:
            course_nature: 课程性质字符串
            
        Returns:
            float: 0-1之间的编码值
        """
        # 定义课程性质的权重映射
        nature_weights = {
            '必修': 1.0,
            '选修': 0.8,
            '公共必修': 0.9,
            '专业必修': 0.95,
            '专业选修': 0.85,
            '公共选修': 0.75,
            '实验': 0.7,
            '实践': 0.65
        }
        
        # 如果找不到对应的权重，返回默认值0.5
        return nature_weights.get(course_nature, 0.5)

class TimeSlotSelectionLSTM:
    def __init__(self):
        self.model = self._build_model()
        
    def _build_model(self):
        """构建时间槽选择的LSTM模型"""
        # 时间特征输入 (batch_size, sequence_length, 4)
        time_input = Input(shape=(None, 4), name='time_input')
        
        # 任务特征输入 (batch_size, 3)
        task_input = Input(shape=(3,), name='task_input')
        
        # LSTM处理时间特征
        lstm_units = 32
        time_lstm = LSTM(lstm_units, return_sequences=True, 
                        kernel_initializer='glorot_uniform',
                        recurrent_initializer='orthogonal')(time_input)
        
        # 注意力机制
        attention_output = Attention(use_scale=True)([time_lstm, time_lstm])
        
        # 全局池化
        time_features = GlobalAveragePooling1D()(attention_output)
        
        # 合并特征
        merged = Concatenate()([time_features, task_input])
        
        # 全连接层
        dense = Dense(16, activation='relu')(merged)
        
        # 输出层，使用sigmoid而不是softmax，因为我们只需要一个概率值
        output = Dense(1, activation='sigmoid', 
                      kernel_initializer='glorot_uniform')(dense)
        
        # 构建模型
        model = Model(inputs=[time_input, task_input], outputs=output)
        
        # 使用二元交叉熵损失函数和Adam优化器
        optimizer = Adam(learning_rate=0.001)
        model.compile(optimizer=optimizer, 
                     loss='binary_crossentropy',
                     metrics=['accuracy'])
        
        return model
        
    def prepare_time_features(self, slot, task, schedule_model):
        """准备时间槽特征"""
        # 1. 计算该时间模式覆盖的周次数
        pattern_weeks = len([w for w in range(schedule_model.week_range[0], schedule_model.week_range[1]+1) 
                           if schedule_model._check_week_available(w, slot.day, slot.period)])
        total_weeks = schedule_model.week_range[1] - schedule_model.week_range[0] + 1
        weeks_coverage = pattern_weeks / total_weeks
        
        # 2. 计算学生维度：当天已安排的节次数
        student_day_periods = 0
        if task.class_composition:
            for class_id in task.class_composition.split(','):
                if class_id in schedule_model.occupied_slots['class']:
                    student_day_periods = max(student_day_periods, 
                        len([s for s in schedule_model.occupied_slots['class'][class_id] 
                            if s.week == slot.week and s.day == slot.day]))
        student_day_periods = student_day_periods / schedule_model.total_periods
        
        # 3. 计算教师维度：当天已安排的节次数
        teacher_day_periods = 0
        if task.teacher_id in schedule_model.occupied_slots['teacher']:
            teacher_day_periods = len([s for s in schedule_model.occupied_slots['teacher'][task.teacher_id] 
                                    if s.week == slot.week and s.day == slot.day])
        teacher_day_periods = teacher_day_periods / schedule_model.total_periods
        
        # 4. 计算当前时段在一天中的位置
        period_position = slot.period / schedule_model.total_periods
        
        return [
            weeks_coverage,        # 时间模式覆盖的周次比例
            student_day_periods,   # 学生当天已安排课程比例
            teacher_day_periods,   # 教师当天已安排课程比例
            period_position        # 当前节次在一天中的位置
        ]
        
    def prepare_task_features(self, task):
        """准备任务特征"""
        # 1. 指定开始节次（如果有）
        if task.assigned_time and ':' in task.assigned_time:
            try:
                period = int(task.assigned_time.split(':')[1])
                start_period = period / 8  # 归一化
            except:
                start_period = 0.5  # 默认值
        else:
            start_period = 0.5
            
        # 2. 偏好时段（上午=0.3，下午=0.6，晚上=0.9，默认=0.5）
        if task.assigned_time and '-' in task.assigned_time:
            time_slot = task.assigned_time.split('-')[0]
            if '上午' in time_slot:
                preferred_slot = 0.3
            elif '下午' in time_slot:
                preferred_slot = 0.6
            elif '晚上' in time_slot:
                preferred_slot = 0.9
            else:
                preferred_slot = 0.5
        else:
            preferred_slot = 0.5
            
        # 3. 是否在体育课后（暂时默认为0.5，后续可以根据实际课表判断）
        after_pe = 0.5
        
        return [
            start_period,    # 指定开始节次
            preferred_slot,  # 偏好时段
            after_pe        # 是否在体育课后
        ]
        
    def _check_week_available(self, week, day, period):
        """检查指定周次是否可用"""
        # TODO: 实现周次可用性检查逻辑
        return True
