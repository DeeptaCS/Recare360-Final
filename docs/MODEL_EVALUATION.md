# ReCare 360 model evaluation

Selected: **xgboost** (`xgboost-202611271621`) by validation PR-AUC.

| Model | Val PR-AUC | Test PR-AUC | Test ROC-AUC | Test Recall | Test Precision | Test F1 |
|---|---|---|---|---|---|---|
| logistic_regression | 0.207 | 0.203 | 0.656 | 0.635 | 0.167 | 0.265 |
| random_forest | 0.204 | 0.210 | 0.664 | 0.581 | 0.178 | 0.272 |
| xgboost | 0.212 | 0.208 | 0.658 | 0.539 | 0.180 | 0.270 |

## Selected model (calibrated) - held-out test set
```json
{
  "roc_auc": 0.6558292466603522,
  "pr_auc": 0.2010765181081841,
  "precision": 0.18028809704321455,
  "recall": 0.5365523465703971,
  "f1": 0.26988991033934856,
  "brier": 0.09573042392730713,
  "threshold": 0.1459459513425827,
  "confusion_matrix": {
    "tn": 12180,
    "fp": 5406,
    "fn": 1027,
    "tp": 1189
  },
  "calibration": [
    {
      "bin": "0.0-0.1",
      "n": 8689,
      "mean_predicted": 0.0627562627196312,
      "observed_rate": 0.06352859937852458
    },
    {
      "bin": "0.1-0.2",
      "n": 9200,
      "mean_predicted": 0.13400717079639435,
      "observed_rate": 0.13043478260869565
    },
    {
      "bin": "0.2-0.3",
      "n": 1571,
      "mean_predicted": 0.2247457355260849,
      "observed_rate": 0.21005728835136855
    },
    {
      "bin": "0.3-0.4",
      "n": 218,
      "mean_predicted": 0.3537680506706238,
      "observed_rate": 0.3394495412844037
    },
    {
      "bin": "0.4-0.5",
      "n": 71,
      "mean_predicted": 0.4531697630882263,
      "observed_rate": 0.4788732394366197
    },
    {
      "bin": "0.5-0.6",
      "n": 49,
      "mean_predicted": 0.5108267068862915,
      "observed_rate": 0.5102040816326531
    },
    {
      "bin": "0.9-1.0",
      "n": 4,
      "mean_predicted": 0.9752366542816162,
      "observed_rate": 0.25
    }
  ]
}
```

## Limitations
- Trained on 1999-2008 US diabetes-encounter data; may not generalise to other populations or eras.
- Probabilities are isotonic-calibrated on a validation split; risk thresholds are configurable and NOT clinically validated.
- Feature contributions are statistical associations in the model, not clinical causation.