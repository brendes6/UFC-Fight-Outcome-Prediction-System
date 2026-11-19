package main

import "os"

// Four networks and one scaler share the existing pit-v3 feature contract.
type ModelSpec struct {
	File   string
	Weight float32
}

type ServingBundle struct {
	Prefix         string
	FeatureVersion string
	SavedOrder     []string
	Models         []ModelSpec
}

func servingBundle() *ServingBundle {
	prefix := os.Getenv("MODEL_PREFIX")
	if prefix == "" {
		prefix = "production/nn4"
	}
	models := make([]ModelSpec, 0, 4)
	for _, seed := range []string{"7", "42", "43", "44"} {
		models = append(models, ModelSpec{File: "nn_seed" + seed + ".onnx", Weight: 0.25})
	}
	return &ServingBundle{Prefix: prefix, FeatureVersion: featureVersion,
		SavedOrder: finalFeatures, Models: models}
}
