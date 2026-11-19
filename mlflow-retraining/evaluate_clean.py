"""Evaluate the four-network recipe without MLflow or publishing."""

from main import average_probs, event_split, metrics, prepare_frame, train_models
from model_util import load_data


def main():
    frame, X, y = prepare_frame(load_data())
    fit, stop, scored = event_split(frame, 0.70, 0.15)
    scaler, models = train_models(X, y, fit, stop)
    probabilities = average_probs(models, scaler.transform(X[scored]).astype("float32"))
    eligible = ((frame.iloc[scored]["RedExperience"] > 0)
                & (frame.iloc[scored]["BlueExperience"] > 0)).to_numpy()
    print(f"Scored {len(scored)} fights, {eligible.sum()} eligible")
    print("All:", metrics(probabilities, y[scored]))
    print("Eligible:", metrics(probabilities[eligible], y[scored][eligible]))


if __name__ == "__main__":
    main()
