from datetime import datetime, timezone, timedelta
from app.extensions import db

# 设置中国时区（UTC+8）
china_timezone = timezone(timedelta(hours=8))

class ScheduleResults(db.Model):
    __tablename__ = 'schedule_results'

    result_id = db.Column(db.Integer, primary_key=True)
    session_id = db.Column(db.Integer, nullable=False, index=True)  # 排课会话ID
    task_id = db.Column(db.Integer, nullable=False)  # 排课任务ID
    course_id = db.Column(db.Integer, nullable=False)  # 课程ID
    course_name = db.Column(db.String(100), nullable=False)  # 课程名称
    teacher_id = db.Column(db.Integer, nullable=False)  # 教师ID

    # 课时信息
    continuous_periods = db.Column(db.Integer, nullable=False, default=1)  # 连排节数
    continuous_period_index = db.Column(db.Integer, nullable=False, default=1)  # 当前是连排中的第几节 (1,2,...)
    course_order = db.Column(db.Integer, nullable=False)  # 当前是本课程的第几次课 (1,2,...,16)
    total_course_count = db.Column(db.Integer, nullable=False)  # 课程总课时数

    class_composition = db.Column(db.String(255), nullable=False)  # 班级组成（逗号分隔的班级ID）

    # 时间信息
    week = db.Column(db.Integer, nullable=False)  # 周次
    day = db.Column(db.Integer, nullable=False)  # 星期
    period = db.Column(db.Integer, nullable=False)  # 节次

    # 地点信息
    campus = db.Column(db.String(100), nullable=False, default='主校区')  # 校区信息（例如：主校区、东校区、西校区等）
    building_id = db.Column(db.Integer, nullable=False)  # 教学楼ID
    classroom_id = db.Column(db.Integer, nullable=False)  # 教室ID

    # 匹配度信息
    matching_score_id = db.Column(db.Integer, nullable=True)  # 关联到匹配度表

    # 记录管理
    status = db.Column(db.String(20), nullable=False, default='active')  # 状态：active/deleted
    is_scheduled = db.Column(db.Boolean, nullable=False, default=False)  # 是否排课成功
    failure_reason = db.Column(db.String(255), nullable=True)  # 排课失败原因

    created_at = db.Column(db.DateTime, default=lambda: datetime.now(china_timezone))
    updated_at = db.Column(db.DateTime, default=lambda: datetime.now(china_timezone), onupdate=lambda: datetime.now(china_timezone))

    def to_dict(self):
        """将对象转换为字典"""
        return {
            'id': self.id,
            'session_id': self.session_id,
            'task_id': self.task_id,
            'course_id': self.course_id,
            'course_name': self.course_name,
            'teacher_id': self.teacher_id,
            'continuous_periods': self.continuous_periods,
            'continuous_period_index': self.continuous_period_index,
            'course_order': self.course_order,
            'total_course_count': self.total_course_count,
            'class_composition': self.class_composition,
            'week': self.week,
            'day': self.day,
            'period': self.period,
            'campus': self.campus,
            'building_id': self.building_id,
            'classroom_id': self.classroom_id,
            'matching_score_id': self.matching_score_id,
            'status': self.status,
            'is_scheduled': self.is_scheduled,
            'failure_reason': self.failure_reason,  # 新增字段
            'created_at': self.created_at.strftime('%Y-%m-%d %H:%M:%S'),
            'updated_at': self.updated_at.strftime('%Y-%m-%d %H:%M:%S')
        }
