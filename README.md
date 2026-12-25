# SmartScheduler — Individual Project Component

## New: Local Scheduling Website

A Python/Flask + MySQL website now adapts this personal scheduling component. It includes editable teaching tasks and rooms, the existing soft/hard constraint structures, plan versioning, run history, weekly timetable views, locked assignments, and JSON import/export.

```bash
.venv/bin/python scripts/dev.py
```

Open <http://127.0.0.1:5050>. See [Website setup, constraints, API and tests](docs/WEB.md) for installation and the exact supported rule semantics. A verified [small input](example/input/web_sample.json) produces this [actual output](output/web_sample_result.json): 6 tasks, 16 weekly events, and 32 periods, all scheduled and audited.

The original code and interfaces under `app/` are retained as the original scheduling component. The website uses the new `scheduling_module/` constraint adapter to implement configurable rules that were not fully connected in the original code. Its results identify this separate engine explicitly. The legacy implementation notes below describe the original personal component; the new frontend and adapter are documented separately.

## Overview

SmartScheduler is an intelligent course-scheduling system designed for higher-education administration. The complete team project has been integrated and implemented. This repository separately presents the component for which I was personally responsible, focusing on academic data modeling, scheduling constraints, candidate timetable generation, genetic algorithm optimization, schedule evaluation, and result persistence.

> **Important: This repository contains only the component developed by me individually before it was integrated with the work of the other team members. The complete team project has already been integrated and implemented; this repository intentionally publishes only my personal contribution.**
>
> Features implemented by other team members, including the complete frontend, user and permission system, administrative features, shared interfaces, and final system integration, are not included in this repository. Their absence here does not indicate that they are absent from the completed team project.

## Scope of My Individual Work

This repository currently covers:

- Data models for teachers, classes, courses, classrooms, and teaching buildings;
- Data structures for scheduling tasks, scheduling sessions, and results;
- Basic settings, forbidden-time settings, priorities, special rules, and time constraints;
- Excel import endpoints for academic data;
- Teacher, class, and classroom conflict detection;
- Classroom capacity, consecutive-period, assigned-time, and assigned-location constraints;
- Candidate schedule generation and optimization using a genetic algorithm;
- Teacher-time, class-time, classroom-match, and resource-utilization evaluation;
- Experimental machine-learning-assisted schedule quality prediction;
- Schedule result persistence and experimental AI-generated analysis reports.

The following parts of the completed team project are outside the scope of this repository because they were handled through team collaboration or by other members:

- A complete web frontend or academic administration interface;
- A complete authentication, user, role, and permission system;
- A finalized team-wide API and data contract;
- Asynchronous scheduling jobs, progress tracking, and production deployment;
- Complete automated tests, performance tests, and real-world acceptance testing;
- Business modules assigned to other team members.

## Core Workflow

```text
Excel / MySQL academic data
            ↓
Load scheduling sessions, tasks, and constraints
            ↓
Generate multiple candidate timetables
            ↓
Genetic selection, crossover, and mutation
            ↓
Rule-based fitness and ML-assisted evaluation
            ↓
Select and persist a preferred solution
            ↓
Generate statistics and experimental AI analysis
```

## Technology Stack

- Python and Flask
- MySQL and Flask-SQLAlchemy
- Pandas, OpenPyXL, and NumPy
- Genetic algorithm
- TensorFlow/Keras LSTM as an experimental scheduling aid
- XGBoost/Joblib for auxiliary schedule quality evaluation
- Flask-JWT-Extended, Flask-Bcrypt, and Flask-Mail

## Project Structure

```text
SmartScheduler/
├── app/
│   ├── blueprints/
│   │   ├── algorithm/       # Scheduling, genetic algorithm, and evaluation
│   │   ├── upload/          # Excel import endpoints
│   │   ├── auth/            # Authentication blueprint placeholder
│   │   └── admin/           # Administration blueprint placeholder
│   ├── models/              # SQLAlchemy data models
│   ├── static/              # Minimal scheduling trigger page
│   ├── config.py            # Application configuration for this component
│   └── __init__.py          # Flask application factory
├── instance/
│   ├── smart_scheduler.sql  # Database schema and sample academic data
│   └── fitness_results.sql  # Example fitness result and AI analysis
├── output/                  # Scheduling output directory
├── requirements.txt         # Original development dependency snapshot
└── run.py                   # Application entry point
```

Important algorithm files:

- `app/blueprints/algorithm/schedule_model.py`: schedule generation, constraint checks, occupancy matrices, and fitness calculation;
- `app/blueprints/algorithm/genetic_solver.py`: population initialization, selection, crossover, mutation, and result persistence;
- `app/blueprints/algorithm/eva_model/`: schedule quality model and training data;
- `app/blueprints/algorithm/use_model.py`: experimental AI-based schedule analysis.

## Data Model Summary

The system's data can be divided into four groups:

1. Academic data: departments, majors, major directions, courses, teachers, classes, buildings, and classrooms;
2. Scheduling tasks: courses, teachers, class composition, student count, teaching hours, consecutive periods, and assigned times or locations;
3. Scheduling configuration: daily periods, basic settings, forbidden settings, priorities, special rules, and time constraints;
4. Scheduling process and results: scheduling sessions, task associations, task status, fitness results, and final timetable entries.

## Scheduling Constraints

The current implementation considers constraints and preferences such as:

- Teacher, class, and classroom time conflicts;
- Classroom capacity;
- Consecutive teaching periods;
- Assigned classrooms, buildings, campuses, and times;
- School-, teacher-, course-, and class-level forbidden periods;
- Classroom concentration preferences;
- Daily period divisions and special scheduling rules.

Teacher, class, and classroom conflicts are core feasibility constraints. Preferences such as time suitability, classroom concentration, and resource utilization help distinguish the quality of otherwise feasible schedules.

## Evaluation Metrics

Candidate schedules are primarily evaluated using:

- Teacher-time suitability;
- Class-time suitability;
- Classroom matching;
- Resource utilization;
- An overall fitness score or predicted schedule quality score.

## Sample Data and Outputs

The repository contains the following sample or experimental artifacts:

- `instance/smart_scheduler.sql`: database schema and sample academic data;
- `instance/fitness_results.sql`: one example fitness result and AI-generated analysis report;
- `app/blueprints/algorithm/eva_model/synthetic_schedule_data.csv`: synthetic training data for the schedule quality model;
- `app/blueprints/algorithm/training_data.jsonl`: training examples for schedule analysis;
- `app/blueprints/algorithm/eva_model/xgb_schedule_model.joblib`: a saved evaluation model.

`output/scheduling_results_20250220_032918.json` is currently empty and should not be treated as a valid timetable example. The repository therefore contains example evaluation and analysis output, but not yet a complete, presentation-ready timetable JSON file.

### Reproducible Example Run

The SQL dump at `example/input/smart_scheduler.sql` contains academic master data and 1,365 scheduling tasks. It does not contain the session-level tables expected by the Flask scheduling path, so the repository includes a dependency-free offline adapter that uses the scheduling settings embedded in each task row:

```bash
python scripts/generate_example_output.py
```

The command writes `output/example_schedule.json`. The checked example run schedules 1,205 of 1,365 tasks into 29,968 weekly timetable entries. The generated validation report contains zero teacher conflicts, zero class conflicts, zero classroom conflicts, and zero capacity violations. The remaining 160 tasks are retained in `failed_task_details` with explicit reasons; they are not reported as successfully scheduled.

The offline adapter is a reproducible integration example for the supplied SQL, not a replacement for the main genetic algorithm. Once the team provides the missing scheduling session and configuration tables, the same input should be tested through the main Flask/SQLAlchemy workflow.

## Local Setup

### 1. Prepare the Environment

A Python virtual environment and an accessible MySQL instance are recommended. The database structure and partial sample data are available in:

```text
instance/smart_scheduler.sql
instance/fitness_results.sql
```

### 2. Configure the Application

This published component uses environment variables for database, email, JWT, and external model configuration. Any credentials that appeared in earlier local development copies should be revoked and replaced.

A future environment configuration could follow this pattern:

```bash
DATABASE_URL=mysql+pymysql://USER:PASSWORD@HOST/DATABASE
SECRET_KEY=replace-me
JWT_SECRET_KEY=replace-me
MAIL_USERNAME=replace-me
MAIL_PASSWORD=replace-me
AI_API_KEY=replace-me
```

### 3. Install Dependencies

The existing `requirements.txt` is a UTF-16 dependency snapshot exported from the original Windows development environment. It contains local build paths and platform-specific dependencies, so it is not guaranteed to install successfully on another system.

A clean UTF-8, cross-platform, and verified dependency file is recommended when reproducing this independently published component outside its original development environment.

### 4. Start the Application

After configuring the database and dependencies, start the application from the project root:

```bash
python run.py
```

The minimal test page is served at:

```text
http://127.0.0.1:5000/
```

The current scheduling entry points include:

```text
POST /run_schedule
POST /api/algorithm/run_genetic_schedule
```

These endpoints reflect the independently published personal component. The integrated team system may expose them through a different shared interface.

## Current Limitations

Known limitations include:

- The scheduling function currently overrides `session_id` with the fixed value `1`;
- The algorithm blueprint route does not correctly return the result of the internal scheduling function;
- The default population size and tournament selection size can be incompatible;
- Scheduling logic, HTTP handling, database access, and transactions are tightly coupled;
- Authentication and administration endpoints are not implemented;
- The frontend is only a minimal algorithm trigger page;
- `ScheduleResults.to_dict()` references a primary-key name that needs correction;
- Database migrations, automated tests, and deployment configuration are missing;
- LSTM, XGBoost, and AI analysis are experimental enhancements and should not be required for the basic scheduling workflow.

## Notes for Independent Reproduction

When reproducing this personal component separately from the completed team system, the recommended priorities are:

1. Define a shared scheduling request, response, and error contract;
2. Remove the fixed session ID and define the scheduling session lifecycle;
3. Separate the scheduling algorithm from Flask requests and database transactions;
4. Explicitly distinguish hard constraints from soft preferences;
5. Prepare a small, deterministic dataset that can be checked manually;
6. Standardize environment variables, dependencies, migrations, and logging;
7. Connect the algorithm to equivalent frontend, authentication, and administration modules if a standalone deployment is required.

## Project Status

This repository should be understood as the algorithm and backend component that I personally contributed to a larger team project. The complete project has already been integrated and implemented; this repository isolates my work so that my individual responsibilities and technical contribution can be reviewed clearly.

Because the repository intentionally excludes modules owned by other team members, it should not be used to judge the completeness of the delivered team system. The code and documentation here are limited to my published individual contribution.
