from datetime import datetime, timedelta, timezone
from app.extensions import db

china_timezone = timezone(timedelta(hours=8))

class ClassSchedule(db.Model):
    __tablename__ = 'class_schedule'

    # 班级作息 ID (自增主键)
    id = db.Column(db.Integer, primary_key=True, autoincrement=True)

    # 关联的排课会话 ID
    session_id = db.Column(db.Integer, db.ForeignKey('scheduling_session.id'), nullable=False)

    # 总节次
    total_periods = db.Column(db.Integer, nullable=False)

    # 上午的节次数量
    morning_periods = db.Column(db.Integer, nullable=False)

    # 下午的节次数量
    afternoon_periods = db.Column(db.Integer, nullable=False)

    # 晚上的节次数量
    evening_periods = db.Column(db.Integer, nullable=False)

    # 上午开始时间列表
    morning_start_times = db.Column(db.String(255), nullable=False)

    # 下午开始时间列表
    afternoon_start_times = db.Column(db.String(255), nullable=False)

    # 晚上开始时间列表
    evening_start_times = db.Column(db.String(255), nullable=False)

    # 课程时长（分钟）
    class_duration = db.Column(db.Integer, nullable=False)

    # 课间时长（分钟）
    break_duration = db.Column(db.Integer, nullable=False)

    # 创建时间
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(china_timezone))

    # 最后更新时间
    updated_at = db.Column(db.DateTime, default=lambda: datetime.now(china_timezone), onupdate=lambda: datetime.now(china_timezone))

    # 关联排课会话
    session = db.relationship('SchedulingSession', backref=db.backref('class_schedule', uselist=False),
                              cascade="all, delete")


    def to_dict(self):
        """将班级作息信息转换为字典格式"""
        return {
            'session_id': self.session_id,
            'total_periods': self.total_periods,
            'morning_periods': self.morning_periods,
            'afternoon_periods': self.afternoon_periods,
            'evening_periods': self.evening_periods,
            'morning_start_times': self.morning_start_times,
            'afternoon_start_times': self.afternoon_start_times,
            'evening_start_times': self.evening_start_times,
            'morning_end_times': self.calculate_end_times(self.morning_start_times, self.morning_periods),
            'afternoon_end_times': self.calculate_end_times(self.afternoon_start_times, self.afternoon_periods),
            'evening_end_times': self.calculate_end_times(self.evening_start_times, self.evening_periods),
            'class_duration': self.class_duration,  # 返回课程时长
            'break_duration': self.break_duration,  # 返回课间时长
            'created_at': self.created_at.strftime('%Y-%m-%d %H:%M:%S'),
            'updated_at': self.updated_at.strftime('%Y-%m-%d %H:%M:%S')
        }

    def calculate_end_times(self, start_times, periods):
        """计算结束时间"""
        if not start_times:  # 检查开始时间是否为空
            return None  # 或者返回一个默认的结束时间，如 '00:00'

        # 使用模型中保存的课程时长和课间时长
        class_duration = timedelta(minutes=self.class_duration)
        break_duration = timedelta(minutes=self.break_duration)

        try:
            # 计算结束时间
            start_time = datetime.strptime(start_times, "%H:%M")
            end_time = start_time + (class_duration + break_duration) * (periods - 1) + class_duration  # 加上最后一节课时长

            return end_time.strftime("%H:%M")
        except ValueError:
            # 如果解析时间格式失败，记录错误并返回 None
            return None

