import pandas as pd
import numpy as np
from sklearn.model_selection import train_test_split
from xgboost import XGBRegressor
import joblib
import os

def generate_synthetic_data(n_samples=1000):
    """Generate synthetic data for schedule evaluation metrics"""
    np.random.seed(42)
    
    # Generate teacher time sub-scores
    teacher_time_distribution = np.random.normal(0.85, 0.1, n_samples).clip(0, 1)  # Period distribution
    teacher_daily_load = np.random.normal(0.83, 0.1, n_samples).clip(0, 1)        # Daily workload
    teacher_continuous = np.random.normal(0.80, 0.12, n_samples).clip(0, 1)       # Continuous periods
    
    # Generate class time sub-scores
    class_time_distribution = np.random.normal(0.85, 0.1, n_samples).clip(0, 1)   # Period distribution
    class_daily_load = np.random.normal(0.83, 0.1, n_samples).clip(0, 1)         # Daily workload
    class_continuous = np.random.normal(0.80, 0.12, n_samples).clip(0, 1)        # Continuous periods
    
    # Generate classroom sub-scores
    room_capacity = np.random.normal(0.82, 0.12, n_samples).clip(0, 1)           # Capacity matching
    room_assigned = np.random.normal(0.85, 0.1, n_samples).clip(0, 1)            # Assigned room matching
    room_type = np.random.normal(0.83, 0.11, n_samples).clip(0, 1)              # Room type matching
    
    # Generate resource utilization sub-scores
    classroom_usage = np.random.normal(0.80, 0.13, n_samples).clip(0, 1)         # Classroom usage
    time_usage = np.random.normal(0.78, 0.13, n_samples).clip(0, 1)             # Time usage
    
    # Calculate main scores
    teacher_time_score = (0.4 * teacher_time_distribution + 
                         0.4 * teacher_daily_load + 
                         0.2 * teacher_continuous)
    
    class_time_score = (0.4 * class_time_distribution + 
                       0.4 * class_daily_load + 
                       0.2 * class_continuous)
    
    classroom_score = (0.4 * room_capacity + 
                      0.3 * room_assigned + 
                      0.3 * room_type)
    
    resource_score = (0.6 * classroom_usage + 
                     0.4 * time_usage)
    
    # Create DataFrame
    data = pd.DataFrame({
        # Main scores
        "teacher_time_score": teacher_time_score,
        "class_time_score": class_time_score,
        "classroom_score": classroom_score,
        "resource_score": resource_score,
        
        # Teacher time sub-scores
        "teacher_period_distribution": teacher_time_distribution,
        "teacher_daily_workload": teacher_daily_load,
        "teacher_continuous_periods": teacher_continuous,
        
        # Class time sub-scores
        "class_period_distribution": class_time_distribution,
        "class_daily_workload": class_daily_load,
        "class_continuous_periods": class_continuous,
        
        # Classroom sub-scores
        "room_capacity_match": room_capacity,
        "room_assignment_match": room_assigned,
        "room_type_match": room_type,
        
        # Resource utilization sub-scores
        "classroom_usage": classroom_usage,
        "time_usage": time_usage,
    })
    
    # Generate total score
    scores = (
        0.3 * data["teacher_time_score"] +      # Teacher time score weight 0.3
        0.3 * data["class_time_score"] +        # Class time score weight 0.3
        0.2 * data["classroom_score"] +         # Classroom score weight 0.2
        0.2 * data["resource_score"] +          # Resource score weight 0.2
        np.random.normal(0, 0.02, n_samples)    # Add small random noise
    ).clip(0, 1)  # Ensure scores are between 0 and 1
    
    data["total_score"] = scores
    return data

def train_and_save_model(data_path=None):
    """Train and save XGBoost model"""
    # Use synthetic data if no data path provided
    if data_path is None:
        print("Using synthetic data for training...")
        data = generate_synthetic_data()
    else:
        print(f"Loading training data from {data_path}...")
        data = pd.read_csv(data_path, encoding='utf-8')
    
    # Prepare features and target
    X = data[["teacher_time_score", "class_time_score", "classroom_score", "resource_score"]]
    y = data["total_score"]
    
    # Split training and test sets
    X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, random_state=42)
    
    # Create and train model
    print("Starting XGBoost model training...")
    model = XGBRegressor(
        n_estimators=100,
        learning_rate=0.1,
        max_depth=3,
        random_state=42
    )
    model.fit(X_train, y_train)
    
    # Evaluate model
    train_score = model.score(X_train, y_train)
    test_score = model.score(X_test, y_test)
    print(f"Model training completed:")
    print(f"Training R-squared score: {train_score:.4f}")
    print(f"Test R-squared score: {test_score:.4f}")
    
    # Feature importance
    feature_importance = pd.DataFrame({
        'feature': X.columns,
        'importance': model.feature_importances_
    }).sort_values('importance', ascending=False)
    print("\nFeature importance:")
    print(feature_importance)
    
    # Save model
    model_dir = os.path.dirname(os.path.abspath(__file__))
    model_path = os.path.join(model_dir, 'xgb_schedule_model.joblib')
    joblib.dump(model, model_path)
    print(f"\nModel saved to: {model_path}")
    
    # Generate sample predictions
    print("\nSample predictions:")
    sample_data = X_test.iloc[:5]
    predictions = model.predict(sample_data)
    sample_results = pd.DataFrame({
        'Actual Score': y_test.iloc[:5],
        'Predicted Score': predictions
    })
    print(sample_results)
    
    return model

def predict_schedule_quality(features):
    """Predict schedule quality using saved model"""
    model_dir = os.path.dirname(os.path.abspath(__file__))
    model_path = os.path.join(model_dir, 'xgb_schedule_model.joblib')
    
    try:
        model = joblib.load(model_path)
        predictions = model.predict(features)
        return predictions
    except Exception as e:
        print(f"Model prediction failed: {str(e)}")
        return None

if __name__ == "__main__":
    # Generate and save sample data
    print("Generating synthetic data...")
    synthetic_data = generate_synthetic_data(n_samples=1000)
    data_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'synthetic_schedule_data.csv')
    synthetic_data.to_csv(data_path, index=False, encoding='utf-8')
    print(f"Synthetic data saved to: {data_path}")
    
    # Train and save model
    print("\nStarting model training...")
    model = train_and_save_model(data_path)
    
    # Test prediction functionality
    print("\nTesting prediction functionality...")
    test_data = pd.DataFrame({
        "teacher_time_score": [0.85, 0.75],
        "class_time_score": [0.80, 0.70],
        "classroom_score": [0.75, 0.65],
        "resource_score": [0.70, 0.60]
    })
    predictions = predict_schedule_quality(test_data)
    print("Test data prediction results:")
    print(pd.DataFrame({
        'Input': test_data.to_dict('records'),
        'Predicted Score': predictions
    })) 