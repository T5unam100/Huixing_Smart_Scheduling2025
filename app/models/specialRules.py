from datetime import datetime, timedelta, timezone
from app.extensions import db

china_timezone = timezone(timedelta(hours=8))


class SpecialRules(db.Model):
    """特殊规则模型，用于存储各种特殊排课规则"""
    __tablename__ = 'special_rules'

    # 主键 ID
    id = db.Column(db.Integer, primary_key=True, autoincrement=True)

    # 关联的排课会话 ID
    session_id = db.Column(db.Integer, db.ForeignKey('scheduling_session.id'), nullable=False)

    # 规则类型
    rule_type = db.Column(db.String(50), nullable=False, index=True)

    # 实体类型（teacher/class/course/classroom等）
    entity_type = db.Column(db.String(20), nullable=False, index=True)

    # 实体ID
    entity_id = db.Column(db.Integer, nullable=False, index=True)

    # 实体名称
    entity_name = db.Column(db.String(50), nullable=False, index=True)

    # 时间约束（JSON类型）
    time_constraint = db.Column(db.JSON, nullable=True)

    # 位置约束（String类型）
    location_constraint = db.Column(db.String(50), nullable=True)

    # 优先级（1-10，数字越大优先级越高）
    priority = db.Column(db.Integer, nullable=False, default=5)

    # 是否为硬约束（必须满足）
    is_hard_constraint = db.Column(db.Boolean, nullable=False, default=False)

    # 规则描述
    description = db.Column(db.String(255), nullable=True)

    # 创建时间
    created_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(china_timezone))

    # 更新时间
    updated_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(china_timezone),
                           onupdate=lambda: datetime.now(china_timezone))

    # 关联排课会话（外键关联到 scheduling_session 表）
    session = db.relationship('SchedulingSession',
                              backref=db.backref('special_rules', lazy='dynamic', cascade="all, delete"))

    def to_dict(self):
        """将 SpecialRules 转换为字典格式"""
        return {
            'id': self.id,
            'session_id': self.session_id,
            'rule_type': self.rule_type,
            'entity_type': self.entity_type,
            'entity_id': self.entity_id,
            'entity_name': self.entity_name,
            'time_constraint': self.time_constraint,
            'location_constraint': self.location_constraint,
            'priority': self.priority,
            'is_hard_constraint': self.is_hard_constraint,
            'description': self.description,
            'created_at': self.created_at.strftime('%Y-%m-%d %H:%M:%S'),
            'updated_at': self.updated_at.strftime('%Y-%m-%d %H:%M:%S')
        }
