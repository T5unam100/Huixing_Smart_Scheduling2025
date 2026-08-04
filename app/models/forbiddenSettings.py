from datetime import datetime, timedelta, timezone
from app.extensions import db

china_timezone = timezone(timedelta(hours=8))


class ForbiddenSettings(db.Model):
    __tablename__ = 'forbidden_settings'

    # 主键 ID
    id = db.Column(db.Integer, primary_key=True, autoincrement=True)

    # 排课会话 ID（外键）
    session_id = db.Column(db.Integer, db.ForeignKey('scheduling_session.id'), nullable=False)

    # 实体类型（school/teacher/student/course/classroom/role）
    entity_type = db.Column(db.String(20), nullable=False)

    # 实体 ID（学校/教师/学生/课程/教室/角色ID，school类型可为null）
    entity_id = db.Column(db.String(20), nullable=True)

    # 禁排周次（JSON数组）
    weeks = db.Column(db.JSON, nullable=False)

    # 禁排星期（JSON数组）
    days = db.Column(db.JSON, nullable=False)

    # 禁排节次（JSON数组）
    periods = db.Column(db.JSON, nullable=False)

    # 禁排原因
    reason = db.Column(db.String(255), nullable=False)

    # 创建时间
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(china_timezone))

    # 更新时间
    updated_at = db.Column(db.DateTime, default=lambda: datetime.now(china_timezone), onupdate=lambda: datetime.now(china_timezone))

    # 关联排课会话
    session = db.relationship('SchedulingSession', backref=db.backref('forbidden_settings', lazy=True))

    def to_dict(self):
        """将禁排设置数据转换为字典格式"""
        return {
            'id': self.id,
            'session_id': self.session_id,
            'entity_type': self.entity_type,
            'entity_id': self.entity_id,
            'weeks': self.weeks,
            'days': self.days,
            'periods': self.periods,
            'reason': self.reason,
            'created_at': self.created_at.strftime('%Y-%m-%d %H:%M:%S'),
            'updated_at': self.updated_at.strftime('%Y-%m-%d %H:%M:%S')
        }