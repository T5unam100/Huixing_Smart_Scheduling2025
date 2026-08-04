from datetime import datetime, timedelta, timezone
from app.extensions import db

china_timezone = timezone(timedelta(hours=8))

class TimeConstraints(db.Model):
    __tablename__ = 'time_constraints'

    # 主键 ID
    id = db.Column(db.Integer, primary_key=True, autoincrement=True)

    # 关联的排课会话 ID
    session_id = db.Column(db.Integer, db.ForeignKey('scheduling_session.id'), nullable=False)

    # 教师每天最大排课节次
    teacher_max_daily_periods = db.Column(db.Integer, nullable=False)

    # 教师每周最大排课节次
    teacher_max_weekly_periods = db.Column(db.Integer, nullable=False)

    # 教师上午最大节次
    morning_max_periods = db.Column(db.Integer, nullable=False)

    # 教师下午最大节次
    afternoon_max_periods = db.Column(db.Integer, nullable=False)

    # 教师晚上最大节次
    evening_max_periods = db.Column(db.Integer, nullable=False)

    # 仅限下午排课的体育课
    sport_class_only_afternoon = db.Column(db.Boolean, nullable=False, default=False)

    # 允许体育课后继续安排其他课程
    allow_class_after_sport = db.Column(db.Boolean, nullable=False, default=False)

    # 仅限晚上排课的实验课
    lab_class_only_evening = db.Column(db.Boolean, nullable=False, default=False)

    # 创建时间
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(china_timezone))

    # 最后更新时间
    updated_at = db.Column(db.DateTime, default=lambda: datetime.now(china_timezone), onupdate=lambda: datetime.now(china_timezone))

    # 关联排课会话（外键关联到 schedule_sessions 表）
    session = db.relationship('SchedulingSession', backref=db.backref('time_constraints', uselist=False), cascade="all, delete")

    def to_dict(self):
        """将 TimeConstraints 转换为字典格式"""
        return {
            'id': self.id,
            'session_id': self.session_id,
            'teacher_max_daily_periods': self.teacher_max_daily_periods,
            'teacher_max_weekly_periods': self.teacher_max_weekly_periods,
            'morning_max_periods': self.morning_max_periods,
            'afternoon_max_periods': self.afternoon_max_periods,
            'evening_max_periods': self.evening_max_periods,
            'sport_class_only_afternoon': self.sport_class_only_afternoon,
            'allow_class_after_sport': self.allow_class_after_sport,
            'lab_class_only_evening': self.lab_class_only_evening,
            'created_at': self.created_at.strftime('%Y-%m-%d %H:%M:%S'),
            'updated_at': self.updated_at.strftime('%Y-%m-%d %H:%M:%S')
        }