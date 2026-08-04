from datetime import datetime, timedelta, timezone
from app.extensions import db

china_timezone = timezone(timedelta(hours=8))


class BasicSettings(db.Model):
    __tablename__ = 'basic_settings'

    # 主键 ID
    id = db.Column(db.Integer, primary_key=True, autoincrement=True)

    # 关联的排课会话 ID
    session_id = db.Column(db.Integer, db.ForeignKey('scheduling_session.id'), nullable=False)

    # 最小单元设置（默认值为 'class'）
    min_unit = db.Column(db.String(10), nullable=False, default='class')

    # 是否强制教室容量大于等于班级人数 (默认为 True)
    enforce_capacity = db.Column(db.Boolean, nullable=False)

    # 班级排课教室尽量集中 (默认为 True)
    centralize_class_classrooms = db.Column(db.Boolean, nullable=False)

    # 教师排课教室尽量集中 (默认为 True)
    centralize_teacher_classrooms = db.Column(db.Boolean, nullable=False)

    # 连续设置（JSON 类型）
    consecutive_settings = db.Column(db.JSON, nullable=True)

    # 多学时类型课程连续排
    consecutive_arrangement = db.Column(db.Boolean, nullable=False)

    # 周学时无法被连排节次整除时的处理方式
    remainder_handling = db.Column(db.String(20), nullable=False, default='split')

    # 是否使用固定教室
    use_fixed_classroom = db.Column(db.Boolean, nullable=False)

    # 是否清除现有排课
    clear_existing_schedule = db.Column(db.Boolean, nullable=False)

    # 创建时间
    created_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(china_timezone))

    # 更新时间
    updated_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(china_timezone),
                           onupdate=lambda: datetime.now(china_timezone))

    # 关联排课会话（外键关联到 schedule_sessions 表）
    session = db.relationship('SchedulingSession', backref=db.backref('basic_settings', uselist=False),
                              cascade="all, delete")

    def to_dict(self):
        """将 BasicSettings 转换为字典格式"""
        return {
            'id': self.id,
            'session_id': self.session_id,
            'enforce_capacity': self.enforce_capacity,
            'min_unit': self.min_unit,
            'consecutive_settings': self.consecutive_settings,
            'use_fixed_classroom': self.use_fixed_classroom,
            'clear_existing_schedule': self.clear_existing_schedule,
            'consecutive_arrangement': self.consecutive_arrangement,
            'remainder_handling': self.remainder_handling,
            'centralize_class_classrooms': self.centralize_class_classrooms,
            'centralize_teacher_classrooms': self.centralize_teacher_classrooms,
            'created_at': self.created_at.strftime('%Y-%m-%d %H:%M:%S'),
            'updated_at': self.updated_at.strftime('%Y-%m-%d %H:%M:%S')
        }