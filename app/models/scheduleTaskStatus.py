from datetime import datetime, timedelta, timezone
from app.extensions import db

china_timezone = timezone(timedelta(hours=8))

class ScheduleTaskStatus(db.Model):
    __tablename__ = 'schedule_task_status'

    schedule_task_id = db.Column(db.Integer, primary_key=True)
    session_id = db.Column(db.Integer, db.ForeignKey('scheduling_session.id'), nullable=False)
    status = db.Column(db.String(20), nullable=False)  # running, completed, error
    current_stage = db.Column(db.String(20), nullable=False)
    total_tasks = db.Column(db.Integer, default=0)
    completed_tasks = db.Column(db.Integer, default=0)
    started_at = db.Column(db.DateTime, default=lambda: datetime.now(china_timezone))
    completed_at = db.Column(db.DateTime, nullable=True)

    # 关联
    session = db.relationship('SchedulingSession', backref=db.backref('schedule_task_status', uselist=False),
                              cascade="all, delete")

    def to_dict(self):
        return {
            'schedule_task_id': self.schedule_task_id,
           'session_id': self.session_id,
           'status': self.status,
            'current_stage': self.current_stage,
            'total_tasks': self.total_tasks,
            'completed_tasks': self.completed_tasks,
           'started_at': self.started_at.strftime('%Y-%m-%d %H:%M:%S'),
            'completed_at': self.completed_at.strftime('%Y-%m-%d %H:%M:%S') if self.completed_at else None
        }