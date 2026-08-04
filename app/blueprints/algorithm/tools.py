from typing import List, Set, Dict
from app.models import ScheduleResults, TimeSlot
from app.extensions import db

def find_available_slots_in_same_week(task_id: int, week: int, day: int, period: int) -> List[Dict]:
    """
    Find available time slots in the same week for a given course
    
    Args:
        task_id: Task ID
        week: Current week
        day: Current day
        period: Current period
    
    Returns:
        List[Dict]: List of available time slots, each containing day and period
        Example: [{'day': 2, 'period': 3}, {'day': 3, 'period': 1}, ...]
    """
    try:
        # 1. Get current course information from database
        current_schedule = ScheduleResults.query.filter_by(
            task_id=task_id,
            week=week,
            day=day,
            period=period
        ).first()
        
        if not current_schedule:
            print(f"Course not found: task_id={task_id}, week={week}, day={day}, period={period}")
            return []
            
        # 2. Get related entity information
        teacher_id = current_schedule.teacher_id
        classroom_id = current_schedule.classroom_id
        class_ids = current_schedule.class_composition.split(',')
        continuous_periods = current_schedule.continuous_periods
        
        print(f"Searching course: {current_schedule.course_name}")
        print(f"Teacher: {teacher_id}")
        print(f"Classroom: {classroom_id}")
        print(f"Classes: {class_ids}")
        print(f"Continuous periods: {continuous_periods}")
        
        # 3. Get all related schedules for this week
        # Teacher's schedule
        teacher_schedules = set(
            (s.day, s.period) 
            for s in ScheduleResults.query.filter_by(
                teacher_id=teacher_id,
                week=week
            ).all()
        )
        
        # Classroom's schedule
        classroom_schedules = set(
            (s.day, s.period) 
            for s in ScheduleResults.query.filter_by(
                classroom_id=classroom_id,
                week=week
            ).all()
        )
        
        # Classes' schedules
        class_schedules = set()
        for class_id in class_ids:
            class_schedules.update(
                (s.day, s.period)
                for s in ScheduleResults.query.filter(
                    ScheduleResults.week == week,
                    ScheduleResults.class_composition.like(f"%{class_id}%")
                ).all()
            )
        
        # 4. Find all occupied time slots
        occupied_slots = teacher_schedules | classroom_schedules | class_schedules
        
        # 5. Generate all possible time slots (Monday to Friday, periods 1-8)
        all_possible_slots = []
        for d in range(1, 6):  # Monday to Friday
            for p in range(1, 9 - continuous_periods + 1):  # Consider continuous periods
                # Check if all continuous periods are available
                is_available = True
                for offset in range(continuous_periods):
                    if (d, p + offset) in occupied_slots:
                        is_available = False
                        break
                
                if is_available:
                    # Exclude current time slot
                    if not (d == day and p == period):
                        all_possible_slots.append({
                            'day': d,
                            'period': p,
                            'continuous_periods': continuous_periods
                        })
        
        print(f"Found {len(all_possible_slots)} available time slots")
        return all_possible_slots
        
    except Exception as e:
        print(f"Error while finding available time slots: {str(e)}")
        return []

def format_time_slot(day: int, period: int) -> str:
    """Format time slot display"""
    day_names = {
        1: "Monday",
        2: "Tuesday",
        3: "Wednesday",
        4: "Thursday",
        5: "Friday"
    }
    return f"{day_names.get(day, 'Unknown')} Period {period}"

def get_schedule_details(task_id: int, week: int) -> Dict:
    """
    Get course schedule details for a specific task in a given week
    
    Args:
        task_id: Task ID
        week: Week number
    
    Returns:
        Dict: Course schedule details
    """
    try:
        schedules = ScheduleResults.query.filter_by(
            task_id=task_id,
            week=week
        ).all()
        
        if not schedules:
            return {}
            
        # Get basic information from first record
        first_schedule = schedules[0]
        return {
            'course_name': first_schedule.course_name,
            'teacher_id': first_schedule.teacher_id,
            'classroom_id': first_schedule.classroom_id,
            'class_composition': first_schedule.class_composition,
            'continuous_periods': first_schedule.continuous_periods,
            'schedules': [
                {
                    'day': s.day,
                    'period': s.period,
                    'continuous_index': s.continuous_period_index,
                    'course_order': s.course_order
                }
                for s in schedules
            ]
        }
        
    except Exception as e:
        print(f"Error while getting schedule details: {str(e)}")
        return {}
