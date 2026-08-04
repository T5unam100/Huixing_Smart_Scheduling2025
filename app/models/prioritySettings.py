from datetime import datetime, timezone, timedelta
from app.extensions import db

china_timezone = timezone(timedelta(hours=8))


class PrioritySettings(db.Model):
    __tablename__ = 'priority_settings'

    # 主键 ID
    id = db.Column(db.Integer, primary_key=True, autoincrement=True)

    # 排课会话 ID（外键）
    session_id = db.Column(db.Integer, db.ForeignKey('scheduling_session.id'), nullable=False)

    # 班级所在院系优先（存储院系名称，如 "马克思主义学院"）
    class_department_priority = db.Column(db.String(100), nullable=True)

    # 开课院系优先（存储院系名称，如 "计算机学院"）
    course_department_priority = db.Column(db.String(100), nullable=True)

    # 专业类型优先（存储名称，如 "机械制造与自动化"）
    major_type_priority = db.Column(db.String(100), nullable=True)

    # 学时类型优先（存储 "理论" 或 "实践"）
    hour_type_priority = db.Column(db.String(50), nullable=True)

    # 课程性质优先（存储 "必修课"、"公共基础课" 等）
    course_nature_priority = db.Column(db.String(100), nullable=True)

    # 教室利用率权重（1-10）
    classroom_utilization_weight = db.Column(db.Integer, nullable=False, default=1)

    # 课程分布均匀度权重（1-10）
    course_distribution_weight = db.Column(db.Integer, nullable=False, default=1)

    # 创建时间
    created_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(china_timezone))

    # 更新时间
    updated_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(china_timezone),
                           onupdate=lambda: datetime.now(china_timezone))

    # 关联排课会话
    session = db.relationship('SchedulingSession', backref=db.backref('priority_settings', uselist=False))

    def to_dict(self):
        """将 PrioritySettings 转换为字典格式"""
        return {
            'id': self.id,
            'session_id': self.session_id,
            'class_department_priority': self.class_department_priority,
            'course_department_priority': self.course_department_priority,
            'major_type_priority': self.major_type_priority,
            'hour_type_priority': self.hour_type_priority,
            'course_nature_priority': self.course_nature_priority,
            'classroom_utilization_weight': self.classroom_utilization_weight,
            'course_distribution_weight': self.course_distribution_weight,
            'created_at': self.created_at.strftime('%Y-%m-%d %H:%M:%S'),
            'updated_at': self.updated_at.strftime('%Y-%m-%d %H:%M:%S')
        }
