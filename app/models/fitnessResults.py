from datetime import datetime, timedelta, timezone
from app.extensions import db

china_timezone = timezone(timedelta(hours=8))

class FitnessResults(db.Model):
    """评估结果模型"""
    __tablename__ = 'fitness_results'
    
    fitness_result_id = db.Column(db.Integer, primary_key=True)

    session_id = db.Column(db.Integer, db.ForeignKey('scheduling_session.id'), nullable=False)
    
    # 教师时间匹配度 (0-1) 重要
    teacher_time_fitness = db.Column(db.Float, nullable=False)
    
    # 班级时间匹配度 (0-1) 
    class_time_fitness = db.Column(db.Float, nullable=False)
    
    # 教室匹配度 (0-1)
    classroom_fitness = db.Column(db.Float, nullable=False)
    
    # 资源利用率 (0-1)
    resource_utilization = db.Column(db.Float, nullable=False)
    
    # 教室使用率 (0-1)
    classroom_usage = db.Column(db.Float, nullable=False)
    
    # 容量使用率 (0-1)
    capacity_usage = db.Column(db.Float, nullable=False)
    
    # 时间使用率 (0-1)
    time_usage = db.Column(db.Float, nullable=False)
    
    # 总评估分数 (0-1)
    total_fitness = db.Column(db.Float, nullable=False)

    # 人工智能分析结果
    ai_analysis_result = db.Column(db.String(10000), nullable=False)

    # 创建时间
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(china_timezone))

    # 最后更新时间
    updated_at = db.Column(db.DateTime, default=lambda: datetime.now(china_timezone),
                           onupdate=lambda: datetime.now(china_timezone))

    # 关联排课会话（外键关联到 schedule_sessions 表）
    session = db.relationship('SchedulingSession', 
                            backref=db.backref('fitness_results', 
                                             lazy='dynamic',  # 改为动态加载
                                             cascade="all, delete"),
                            foreign_keys=[session_id])
    
    def to_dict(self):
        """转换为字典格式"""
        return {
            'fitness_result_id': self.fitness_result_id,
            'session_id': self.session_id,
            'teacher_time_fitness': self.teacher_time_fitness,
            'class_time_fitness': self.class_time_fitness,
            'classroom_fitness': self.classroom_fitness,
            'resource_utilization': self.resource_utilization,
            'classroom_usage': self.classroom_usage,
            'capacity_usage': self.capacity_usage,
            'time_usage': self.time_usage,
            'total_fitness': self.total_fitness,
            'ai_analysis_result': self.ai_analysis_result,
            'created_at': self.created_at.strftime('%Y-%m-%d %H:%M:%S'),
            'updated_at': self.updated_at.strftime('%Y-%m-%d %H:%M:%S')
        }
