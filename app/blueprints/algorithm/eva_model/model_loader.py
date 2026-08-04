import os
import pandas as pd
import joblib

def load_model():
    """Load the trained XGBoost model"""
    model_dir = os.path.dirname(os.path.abspath(__file__))
    model_path = os.path.join(model_dir, 'xgb_schedule_model.joblib')
    
    try:
        if not os.path.exists(model_path):
            raise FileNotFoundError("Model file not found. Please run train_model.py first to train and save the model.")
        
        model = joblib.load(model_path)
        print("Model loaded successfully")
        return model
    except Exception as e:
        print(f"Error loading model: {str(e)}")
        return None

def predict_schedule_quality(scores):
    """Predict schedule quality using the loaded model
    
    Args:
        scores (dict): Dictionary containing the four main scores:
            - teacher_time_score (float)
            - class_time_score (float)
            - classroom_score (float)
            - resource_score (float)
    
    Returns:
        float: Predicted quality score, or None if prediction fails
    """
    try:
        model = load_model()
        if model is None:
            return None
            
        # Convert scores to DataFrame with explicit float type
        features = pd.DataFrame({
            "teacher_time_score": [float(scores["teacher_time_score"])],
            "class_time_score": [float(scores["class_time_score"])],
            "classroom_score": [float(scores["classroom_score"])],
            "resource_score": [float(scores["resource_score"])]
        }).astype(float)  # Ensure all columns are float type
        
        # Make prediction
        prediction = model.predict(features)[0]
        return float(prediction)
        
    except Exception as e:
        print(f"Prediction failed: {str(e)}")
        return None

if __name__ == "__main__":
    # Test the model loader
    test_scores = {
        "teacher_time_score": 0.85,
        "class_time_score": 0.80,
        "classroom_score": 0.75,
        "resource_score": 0.70
    }
    
    prediction = predict_schedule_quality(test_scores)
    if prediction is not None:
        print(f"\nTest scores: {test_scores}")
        print(f"Predicted quality score: {prediction:.4f}") 