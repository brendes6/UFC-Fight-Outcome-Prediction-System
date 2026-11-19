package main

import (
	"math"
	"os"
	"path/filepath"
	"testing"

	ort "github.com/yalue/onnxruntime_go"
)

// Set TEST_NN_BUNDLE_DIR and ONNXRUNTIME_LIB_PATH to exercise an exported
// candidate using the same Go inference path as the server.
func TestFourNetworkONNXInference(t *testing.T) {
	dir, library := os.Getenv("TEST_NN_BUNDLE_DIR"), os.Getenv("ONNXRUNTIME_LIB_PATH")
	if dir == "" || library == "" {
		t.Skip("set TEST_NN_BUNDLE_DIR and ONNXRUNTIME_LIB_PATH for ONNX integration")
	}
	ort.SetSharedLibraryPath(library)
	if err := ort.InitializeEnvironment(); err != nil {
		t.Fatal(err)
	}
	defer ort.DestroyEnvironment()
	bundle := servingBundle()
	sessions := make([]*ModelSession, 0, len(bundle.Models))
	for _, spec := range bundle.Models {
		model, err := initNNModel(filepath.Join(dir, spec.File), len(finalFeatures))
		if err != nil {
			t.Fatal(err)
		}
		model.Weight = spec.Weight
		sessions = append(sessions, model)
		defer model.InputTensor.Destroy()
		defer model.OutputTensor.Destroy()
		defer model.Session.Destroy()
	}
	probabilities, err := runEnsembleInference(sessions, make([]float32, len(finalFeatures)))
	if err != nil {
		t.Fatal(err)
	}
	var sum float64
	for _, value := range probabilities {
		if math.IsNaN(float64(value)) || value < 0 || value > 1 {
			t.Fatalf("invalid probability: %v", value)
		}
		sum += float64(value)
	}
	if math.Abs(sum-1) > 1e-5 {
		t.Fatalf("probabilities sum to %v", sum)
	}
}
