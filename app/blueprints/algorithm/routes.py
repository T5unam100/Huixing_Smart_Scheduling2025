import json
import os
from datetime import datetime
from flask import request, jsonify, current_app, Blueprint
from app.extensions import db
from app.models import Class, Teacher, Classroom, ScheduleTask, SessionTaskAssociation, ScheduleResults
from app.blueprints.algorithm.genetic_solver import GeneticScheduler
from app.blueprints.algorithm.schedule_model import ScheduleModel
import logging
from pypinyin import lazy_pinyin
from app.blueprints.algorithm.genetic_solver import run_genetic_schedule
# 定义蓝图
algorithm_bp = Blueprint('algorithm', __name__)

@algorithm_bp.route('/run_genetic_schedule', methods=['GET', 'POST'])
def run(session_id=1):
    run_genetic_schedule(session_id)
    
