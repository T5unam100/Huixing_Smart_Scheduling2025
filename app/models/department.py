from app.extensions import db

class Department(db.Model):
    __tablename__ = 'department'

    # 部门ID (自增主键)
    department_id = db.Column(db.Integer, primary_key=True, autoincrement=True)

    # 部门代码
    department_code = db.Column(db.String(255), nullable=True, unique=True)

    # 部门名称
    department_name = db.Column(db.String(255), nullable=False)

    # 部门序号
    department_number = db.Column(db.Integer, default=None)

    # 部门英文名称
    department_english_name = db.Column(db.String(255), default=None)

    # 部门简称
    department_short_name = db.Column(db.String(255), default=None)

    # 部门地址
    department_address = db.Column(db.String(255), default=None)

    # 是否实体
    is_entity = db.Column(db.Boolean, default=False)

    # 行政负责人
    administrative_leader = db.Column(db.String(255), default=None)

    # 党委负责人
    party_committee_leader = db.Column(db.String(255), default=None)

    # 建立年月
    establishment_date = db.Column(db.String(100), default=None)

    # 失效日期
    expiration_date = db.Column(db.String(100), default=None)

    # 所属单位类别
    unit_type = db.Column(db.String(255), default=None)

    # 所属单位办别
    unit_office_type = db.Column(db.String(255), default=None)

    # 上级部门
    superior_department = db.Column(db.String(255), default=None)

    # 固定教学楼
    fixed_building = db.Column(db.String(255), default=None)

    # 开课院系
    teaching_department = db.Column(db.String(255), default=None)

    # 上课院系
    class_department = db.Column(db.String(255), default=None)

    # 固定电话
    landline_phone = db.Column(db.String(50), default=None)

    # 备注说明
    remarks = db.Column(db.String(255), default=None)

    # 是否启用
    is_enabled = db.Column(db.Boolean, default=False)

    # 是否开课教研室
    is_class_research_room = db.Column(db.Boolean, default=False)

    def to_dict(self):
        """
        将部门数据转换为字典格式，便于传给前端展示
        """
        return {
            'department_id': self.department_id,
            'department_code': self.department_code,
            'department_name': self.department_name,
            'department_number': self.department_number,
            'department_english_name': self.department_english_name,
            'department_short_name': self.department_short_name,
            'department_address': self.department_address,
            'is_entity': self.is_entity,
            'administrative_leader': self.administrative_leader,
            'party_committee_leader': self.party_committee_leader,
            'establishment_date': self.establishment_date,
            'expiration_date': self.expiration_date,
            'unit_type': self.unit_type,
            'unit_office_type': self.unit_office_type,
            'superior_department': self.superior_department,
            'fixed_building': self.fixed_building,
            'teaching_department': self.teaching_department,
            'class_department': self.class_department,
            'landline_phone': self.landline_phone,
            'remarks': self.remarks,
            'is_enabled': self.is_enabled,
            'is_class_research_room': self.is_class_research_room,
        }
