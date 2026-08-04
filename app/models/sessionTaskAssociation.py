from app.extensions import db

class SessionTaskAssociation(db.Model):
    __tablename__ = 'session_task_association'

    # 会话 ID（外键）
    session_id = db.Column(db.Integer, db.ForeignKey('scheduling_session.id'), primary_key=True)

    # 任务 ID（外键）
    task_id = db.Column(db.Integer, db.ForeignKey('schedule_task.task_id'), primary_key=True)

    # 优先级字段
    priority = db.Column(db.Integer, nullable=False, default=0)

    def to_dict(self):
        return {
            'session_id': self.session_id,
            'task_id': self.task_id,
            'priority': self.priority,
        }
