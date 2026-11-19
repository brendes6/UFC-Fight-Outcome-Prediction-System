package main

// Simple test for model/feature parity bundling functions.

import "testing"

func TestServingBundle(t *testing.T) {
	t.Setenv("MODEL_PREFIX", "production/nn4/example")
	bundle := servingBundle()
	if bundle.Prefix != "production/nn4/example" || bundle.FeatureVersion != featureVersion || len(bundle.SavedOrder) != 143 || len(bundle.Models) != 4 {
		t.Fatalf("unexpected serving contract: %+v", bundle)
	}
	want := []string{"nn_seed7.onnx", "nn_seed42.onnx", "nn_seed43.onnx", "nn_seed44.onnx"}
	for i, model := range bundle.Models {
		if model.File != want[i] || model.Weight != 0.25 {
			t.Fatalf("unexpected serving model: %+v", model)
		}
	}
}

func TestFourModelProbabilityAverage(t *testing.T) {
	sessions := make([]*ModelSession, 4)
	results := make([][]float32, 4)
	for i := range sessions {
		sessions[i] = &ModelSession{Weight: 0.25}
		results[i] = make([]float32, 6)
		results[i][i] = 1
	}
	p, err := averageModelProbabilities(results, sessions)
	if err != nil {
		t.Fatal(err)
	}
	for i, value := range p {
		want := float32(0)
		if i < 4 {
			want = 0.25
		}
		if value != want {
			t.Errorf("class %d: got %v", i, value)
		}
	}
}
