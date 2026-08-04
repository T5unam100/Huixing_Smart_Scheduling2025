from datetime import datetime, timezone, timedelta
from app.extensions import db

# 设置中国时区（UTC+8）
china_timezone = timezone(timedelta(hours=8))

class SchedulingSession(db.Model):
    __tablename__ = 'scheduling_session'

    # 会话 ID (自增主键)
    id = db.Column(db.Integer, primary_key=True, autoincrement=True)

    # 关联的用户 ID
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)

    # 创建时间（自动记录，使用中国时区）
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(china_timezone))

    # 最后更新时间（自动更新，使用中国时区）
    updated_at = db.Column(db.DateTime, default=lambda: datetime.now(china_timezone),
                           onupdate=lambda: datetime.now(china_timezone))

    # 排课状态（进行中、已完成、失败等）
    status = db.Column(db.String(50), default='pending', nullable=False)

    # 通过中间表 session_task_association 关联到 ScheduleTask
    tasks = db.relationship(
        'ScheduleTask',
        secondary='session_task_association',
        back_populates='scheduling_sessions'
    )

    # 可选的会话描述信息
    description = db.Column(db.Text)

    def to_dict(self):
        """将会话数据转换为字典格式"""
        return {
            'session_id': self.id,
            'user_id': self.user_id,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
            'status': self.status,
            'description': self.description,
            'task_ids': [task.task_id for task in self.tasks]
        }