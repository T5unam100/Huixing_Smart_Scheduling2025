from app.extensions import db

class Major(db.Model):
    __tablename__ = 'major'

    # 专业ID (自增主键)
    major_id = db.Column(db.Integer, primary_key=True, autoincrement=True)

    # 专业简称
    major_short_name = db.Column(db.String(255))

    # 学制
    duration = db.Column(db.String(255))

    # 英文名称
    english_name = db.Column(db.String(255))

    # 开办状态
    is_established = db.Column(db.String(255))

    # 所属院系
    department = db.Column(db.String(255))

    # 专业名称
    major_name = db.Column(db.String(255), nullable=False)

    # 专业编号
    major_code = db.Column(db.String(255))

    # 培养层次
    education_level = db.Column(db.String(255))

    def to_dict(self):
        """
        将专业数据转换为字典格式，方便将数据返回给前端
        """
        return {
            'major_id': self.major_id,
            'major_short_name': self.major_short_name,
            'duration': self.duration,
            'english_name': self.english_name,
            'is_established': self.is_established,
            'department': self.department,
            'major_name': self.major_name,
            'major_code': self.major_code,
            'education_level': self.education_level
        }
