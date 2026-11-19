package main

import (
	"context"
	"encoding/json"
	"fmt"
	"io"
	"log/slog"
	"math"
	"net/http"
	"os"
	"os/signal"
	"strings"
	"sync"
	"syscall"
	"time"

	"cloud.google.com/go/storage"
	"github.com/gin-contrib/cors"
	"github.com/gin-gonic/gin"
	"github.com/jackc/pgx/v5/pgxpool"
	"github.com/redis/go-redis/v9"
	ort "github.com/yalue/onnxruntime_go"
)

const gcsBucket = "ufc-proj-models"
const featureVersion = "pit-v3"

var finalFeatures = []string{
	"RedWinPct", "BlueWinPct", "WinPctDif", "RedKoPct", "BlueKoPct", "KoPctDif",
	"RedSubPct", "BlueSubPct", "SubPctDif", "RedDecPct", "BlueDecPct", "DecPctDif", "RedLossesByKO", "BlueLossesByKO", "LossesByKODif",
	"RedLossesBySub", "BlueLossesBySub", "LossesBySubDif", "RedLossesByDec", "BlueLossesByDec", "LossesByDecDif", "RedWeightLbs",
	"HeightDif", "ReachDif", "AgeDif", "RedAge", "BlueAge", "SigStrDif", "StrPctDif", "TDDif", "SubAttDif",
	"RedAvgSigStrLanded", "BlueAvgSigStrLanded", "RedAvgTDLanded", "BlueAvgTDLanded", "RedAvgSigStrPct", "BlueAvgSigStrPct",
	"RedAvgSubAtt", "BlueAvgSubAtt", "SigStrAbsorbedDif", "RedSigStrAbsorbed", "BlueSigStrAbsorbed", "AvgRoundsDif",
	"RedAvgRounds", "BlueAvgRounds", "EloDif", "OpponentEloDif", "RedElo", "BlueElo", "WinStreakDif",
	"RedCurrentWinStreak", "BlueCurrentWinStreak", "RedFinishL5", "BlueFinishL5", "FinishL5Dif", "FinishPctDif",
	"BlueWeightLbs", "WeightLbsDif", "RedDaysSinceLastFight", "BlueDaysSinceLastFight",
	"DaysSinceLastFightDif", "RedExperience", "BlueExperience", "ExperienceDif",
	"RedTDAccuracy", "BlueTDAccuracy", "TDAccuracyDif", "RedTDDefense", "BlueTDDefense",
	"TDDefenseDif", "RedSigStrDefense", "BlueSigStrDefense", "SigStrDefenseDif",
	"RedAvgTDAttempted", "BlueAvgTDAttempted", "TDAttemptedDif", "RedRecentWinPct",
	"BlueRecentWinPct", "RecentWinPctDif", "RedRecentSigStrLanded", "BlueRecentSigStrLanded",
	"RecentSigStrDif", "RedRecentSigStrPct", "BlueRecentSigStrPct", "RecentSigStrPctDif",
	"RedRecentTDLanded", "BlueRecentTDLanded", "RecentTDLandedDif", "RedRecentTDDefense",
	"BlueRecentTDDefense", "RecentTDDefenseDif", "RedRecentSubAtt", "BlueRecentSubAtt",
	"RecentSubAttDif", "RedRecentFinishPct", "BlueRecentFinishPct", "RecentFinishPctDif",
	"RedRecentFightTime", "BlueRecentFightTime", "RecentFightTimeDif", "IsTitleBout",
	"NumberOfRounds", "IsFiveRoundBout", "IsMaleBout", "IsFlyweight", "IsBantamweight",
	"IsFeatherweight", "IsLightweight", "IsWelterweight", "IsMiddleweight",
	"IsLightHeavyweight", "IsHeavyweight", "IsStrawweight", "IsCatchweight", "IsOpenweight",
	"RedOrthodox", "BlueOrthodox", "RedSouthpaw", "BlueSouthpaw", "RedSwitch", "BlueSwitch",
	"SameStance", "OppositeStance",
	"RedKDLandedPer15", "BlueKDLandedPer15", "RedKDAbsorbedPer15", "BlueKDAbsorbedPer15",
	"RedRecentKDLandedPer15", "BlueRecentKDLandedPer15", "RedRecentKDAbsorbedPer15", "BlueRecentKDAbsorbedPer15",
	"RedKDHistoryFights", "BlueKDHistoryFights", "RedControlForShare", "BlueControlForShare",
	"RedControlAgainstShare", "BlueControlAgainstShare", "RedRecentControlForShare", "BlueRecentControlForShare",
	"RedRecentControlAgainstShare", "BlueRecentControlAgainstShare", "RedControlHistoryFights", "BlueControlHistoryFights",
}

// Fighter struct - stores all basic fighter stats
// used for eventual input tensor formatting
type Fighter struct {
	// db tags map struct fields to the fighters table columns
	Wins                      int     `db:"Wins"`
	WinsByKO                  int     `db:"WinsByKO"`
	WinsBySubmission          int     `db:"WinsBySubmission"`
	WinsByDecision            int     `db:"WinsByDecision"`
	Losses                    int     `db:"Losses"`
	HeightCms                 float64 `db:"HeightCms"`
	ReachCms                  float64 `db:"ReachCms"`
	AvgSigStrLanded           float64 `db:"AvgSigStrLanded"`
	AvgTDLanded               float64 `db:"AvgTDLanded"`
	AvgSigStrPct              float64 `db:"AvgSigStrPct"`
	AvgSubAtt                 float64 `db:"AvgSubAtt"`
	Stance                    string  `db:"Stance"`
	WeightLbs                 int     `db:"WeightLbs"`
	Age                       int     `db:"Age"`
	KoPct                     float64 `db:"KoPct"`
	SubPct                    float64 `db:"SubPct"`
	DecPct                    float64 `db:"DecPct"`
	AvgRounds                 float64 `db:"AvgRounds"`
	Elo                       float64 `db:"Elo"`
	OpponentElo               float64 `db:"OpponentElo"`
	SigStrAbsorbed            float64 `db:"SigStrAbsorbed"`
	CurrentWinStreak          int     `db:"CurrentWinStreak"`
	FinishL5                  float64 `db:"FinishL5"`
	LossesByKO                int     `db:"LossesByKO"`
	LossesBySub               int     `db:"LossesBySub"`
	LossesByDec               int     `db:"LossesByDec"`
	WinPct                    float64 `db:"WinPct"`
	TotalRoundsFought         int     `db:"TotalRoundsFought"`
	WeightClass               string  `db:"WeightClass"`
	Gender                    string  `db:"Gender"`
	Experience                int     `db:"Experience"`
	TDAccuracy                float64 `db:"TDAccuracy"`
	TDDefense                 float64 `db:"TDDefense"`
	SigStrDefense             float64 `db:"SigStrDefense"`
	AvgTDAttempted            float64 `db:"AvgTDAttempted"`
	RecentWinPct              float64 `db:"RecentWinPct"`
	RecentSigStrLanded        float64 `db:"RecentSigStrLanded"`
	RecentSigStrPct           float64 `db:"RecentSigStrPct"`
	RecentTDLanded            float64 `db:"RecentTDLanded"`
	RecentTDDefense           float64 `db:"RecentTDDefense"`
	RecentSubAtt              float64 `db:"RecentSubAtt"`
	RecentFinishPct           float64 `db:"RecentFinishPct"`
	RecentFightTime           float64 `db:"RecentFightTime"`
	LastFightDate             string  `db:"LastFightDate"`
	FeatureVersion            string  `db:"FeatureVersion"`
	KDLandedPer15             float64 `db:"KDLandedPer15"`
	KDAbsorbedPer15           float64 `db:"KDAbsorbedPer15"`
	RecentKDLandedPer15       float64 `db:"RecentKDLandedPer15"`
	RecentKDAbsorbedPer15     float64 `db:"RecentKDAbsorbedPer15"`
	KDHistoryFights           int     `db:"KDHistoryFights"`
	ControlForShare           float64 `db:"ControlForShare"`
	ControlAgainstShare       float64 `db:"ControlAgainstShare"`
	RecentControlForShare     float64 `db:"RecentControlForShare"`
	RecentControlAgainstShare float64 `db:"RecentControlAgainstShare"`
	ControlHistoryFights      int     `db:"ControlHistoryFights"`
}

// Struct storing metadata of means/std's for
// our input pre-processing, loaded from GCS blob storage
type ScalerMetadata struct {
	FeatureVersion string             `json:"feature_version"`
	Means          map[string]float64 `json:"means"`
	Stds           map[string]float64 `json:"stds"`
	SavedOrder     []string           `json:"saved_order"`
	ServingVersion string             `json:"-"`
}

type rawScalerMetadata struct {
	FeatureVersion string          `json:"feature_version"`
	Means          json.RawMessage `json:"means"`
	Stds           json.RawMessage `json:"stds"`
	SavedOrder     []string        `json:"saved_order"`
}

// Struct for inference results structuring
type PredictionResult struct {
	RedKO   float32 `json:"red_ko"`
	RedSub  float32 `json:"red_sub"`
	RedDec  float32 `json:"red_dec"`
	BlueKO  float32 `json:"blue_ko"`
	BlueSub float32 `json:"blue_sub"`
	BlueDec float32 `json:"blue_dec"`
}

// Softmax function - needed to convert NN logits output
// into real probabilities
func softmax(logits []float32) []float32 {
	var sum float64
	probabilities := make([]float32, len(logits))
	for _, v := range logits {
		sum += math.Exp(float64(v))
	}
	for i, v := range logits {
		probabilities[i] = float32(math.Exp(float64(v)) / sum)
	}
	return probabilities
}

func valuesByFeature(raw json.RawMessage, names []string, fieldName string) (map[string]float64, error) {
	values := map[string]float64{}
	if err := json.Unmarshal(raw, &values); err == nil {
		return values, nil
	}

	var orderedValues []float64
	if err := json.Unmarshal(raw, &orderedValues); err != nil {
		return nil, fmt.Errorf("invalid scaler %s: %v", fieldName, err)
	}
	if len(orderedValues) != len(names) {
		return nil, fmt.Errorf("invalid scaler %s length: got %d, want %d", fieldName, len(orderedValues), len(names))
	}
	for i, name := range names {
		values[name] = orderedValues[i]
	}
	return values, nil
}

func parseScalerMetadata(data []byte) (*ScalerMetadata, error) {
	var raw rawScalerMetadata
	if err := json.Unmarshal(data, &raw); err != nil {
		return nil, err
	}

	savedOrder := raw.SavedOrder
	if len(savedOrder) == 0 {
		savedOrder = finalFeatures
	}

	means, err := valuesByFeature(raw.Means, savedOrder, "means")
	if err != nil {
		return nil, err
	}
	stds, err := valuesByFeature(raw.Stds, savedOrder, "stds")
	if err != nil {
		return nil, err
	}

	meta := &ScalerMetadata{
		FeatureVersion: raw.FeatureVersion,
		Means:          means,
		Stds:           stds,
		SavedOrder:     savedOrder,
	}
	if err := validateScalerMetadata(meta); err != nil {
		return nil, err
	}
	return meta, nil
}

func validateScalerMetadata(meta *ScalerMetadata) error {
	if meta.FeatureVersion != featureVersion {
		return fmt.Errorf("unsupported scaler feature version: %q", meta.FeatureVersion)
	}
	expected := finalFeatures
	if len(meta.SavedOrder) != len(expected) {
		return fmt.Errorf("invalid scaler feature count: got %d, want %d", len(meta.SavedOrder), len(expected))
	}
	for i, name := range expected {
		if meta.SavedOrder[i] != name {
			return fmt.Errorf("invalid scaler feature order at %d: got %s, want %s", i, meta.SavedOrder[i], name)
		}
		mean, ok := meta.Means[name]
		if !ok || math.IsNaN(mean) || math.IsInf(mean, 0) {
			return fmt.Errorf("invalid scaler mean for %s", name)
		}
		std, ok := meta.Stds[name]
		if !ok || std == 0 || math.IsNaN(std) || math.IsInf(std, 0) {
			return fmt.Errorf("invalid scaler std for %s", name)
		}
	}
	return nil
}

// Downloads scaler params JSON from GCS and parses into ScalerMetadata
func loadScalerFromGCS(ctx context.Context, bundle *ServingBundle) *ScalerMetadata {
	client, err := storage.NewClient(ctx)
	if err != nil {
		panic(fmt.Sprintf("Failed to create GCS client: %v", err))
	}
	defer client.Close()

	reader, err := client.Bucket(gcsBucket).Object(bundle.Prefix + "/scaler_params.json").NewReader(ctx)
	if err != nil {
		panic(fmt.Sprintf("Failed to read scaler from GCS: %v", err))
	}
	defer reader.Close()

	data, err := io.ReadAll(reader)
	if err != nil {
		panic(fmt.Sprintf("Failed to read scaler data: %v", err))
	}

	meta, err := parseScalerMetadata(data)
	if err != nil {
		panic(fmt.Sprintf("Failed to parse scaler JSON: %v", err))
	}

	if meta.FeatureVersion != bundle.FeatureVersion {
		panic(fmt.Sprintf("bundle/scaler feature version mismatch: %s vs %s", bundle.FeatureVersion, meta.FeatureVersion))
	}
	for i, name := range bundle.SavedOrder {
		if meta.SavedOrder[i] != name {
			panic(fmt.Sprintf("bundle/scaler feature order mismatch at %d", i))
		}
	}
	meta.ServingVersion = bundle.Prefix
	if versionReader, versionErr := client.Bucket(gcsBucket).Object(bundle.Prefix + "/version.json").NewReader(ctx); versionErr == nil {
		defer versionReader.Close()
		var version struct {
			Version string `json:"version"`
		}
		if json.NewDecoder(versionReader).Decode(&version) == nil && version.Version != "" {
			meta.ServingVersion = version.Version
		}
	}

	slog.Info("loaded scaler from GCS", "features", len(meta.SavedOrder))
	return meta
}

// Downloads ONNX model files from GCS to local disk
func downloadModelsFromGCS(ctx context.Context, bundle *ServingBundle) {
	client, err := storage.NewClient(ctx)
	if err != nil {
		panic(fmt.Sprintf("Failed to create GCS client: %v", err))
	}
	defer client.Close()

	var wg sync.WaitGroup
	for i := range bundle.Models {
		wg.Add(1)
		go func(idx int) {
			defer wg.Done()
			fileName := bundle.Models[idx].File
			gcsPath := bundle.Prefix + "/" + fileName

			reader, err := client.Bucket(gcsBucket).Object(gcsPath).NewReader(ctx)
			if err != nil {
				panic(fmt.Sprintf("Failed to download %s from GCS: %v", gcsPath, err))
			}
			defer reader.Close()

			file, err := os.Create(fileName)
			if err != nil {
				panic(fmt.Sprintf("Failed to create local file %s: %v", fileName, err))
			}
			defer file.Close()

			if _, err := io.Copy(file, reader); err != nil {
				panic(fmt.Sprintf("Failed to write %s: %v", fileName, err))
			}
			slog.Info("downloaded model from GCS", "file", fileName)
		}(i)
	}
	wg.Wait()
}

// ModelSession struct storing information for our ONNX session
type ModelSession struct {
	// mutex serializes access to the reusable input/output tensors below so that
	// concurrent /predict requests can safely share a single session.
	mu           sync.Mutex
	Session      *ort.AdvancedSession
	InputTensor  *ort.Tensor[float32]
	OutputTensor *ort.Tensor[float32]
	Weight       float32
}

// Initialize a neural network ONNX model session
// NN outputs raw logits as a single [1,6] tensor
func initNNModel(modelPath string, featureCount int) (*ModelSession, error) {
	inputTensor, err := ort.NewEmptyTensor[float32](ort.NewShape(1, int64(featureCount)))
	if err != nil {
		return nil, fmt.Errorf("create input tensor: %w", err)
	}
	outputTensor, err := ort.NewEmptyTensor[float32](ort.NewShape(1, 6))
	if err != nil {
		return nil, fmt.Errorf("create output tensor: %w", err)
	}

	session, err := ort.NewAdvancedSession(modelPath,
		[]string{"input"}, []string{"output"},
		[]ort.Value{inputTensor}, []ort.Value{outputTensor}, nil)
	if err != nil {
		return nil, fmt.Errorf("create NN session: %w", err)
	}

	return &ModelSession{
		Session:      session,
		InputTensor:  inputTensor,
		OutputTensor: outputTensor,
	}, nil
}

// Initialize all ONNX models concurrently
// Downloads models from GCS first, then loads them into ONNX sessions
func initAllModels(ctx context.Context, bundle *ServingBundle, featureCount int) []*ModelSession {
	// Download latest models from GCS blob storage
	downloadModelsFromGCS(ctx, bundle)

	// Path to the ONNX Runtime shared library. Defaults to the Linux .so
	// shipped in the container/prod image; override with ONNXRUNTIME_LIB_PATH
	// for local runs (e.g. a macOS libonnxruntime.dylib) so the service can be
	// exercised outside the container.
	libPath := os.Getenv("ONNXRUNTIME_LIB_PATH")
	if libPath == "" {
		libPath = "onnxruntime.so"
	}
	ort.SetSharedLibraryPath(libPath)
	if err := ort.InitializeEnvironment(); err != nil {
		panic(fmt.Sprintf("Failed to initialize ONNX runtime: %v", err))
	}

	sessions := make([]*ModelSession, len(bundle.Models))
	errs := make([]error, len(bundle.Models))
	var wg sync.WaitGroup

	for i := range bundle.Models {
		wg.Add(1)
		go func(idx int) {
			defer wg.Done()
			ms, err := initNNModel(bundle.Models[idx].File, featureCount)
			if err != nil {
				errs[idx] = err
				return
			}
			ms.Weight = bundle.Models[idx].Weight
			sessions[idx] = ms
		}(i)
	}
	wg.Wait()

	for idx, err := range errs {
		if err != nil {
			panic(fmt.Sprintf("Failed to initialize model %s: %v", bundle.Models[idx].File, err))
		}
	}
	return sessions
}

// Function to run inference using our ONNX session
// Returns probabilities by applying softmax to the network's logits.
//
// Each ModelSession owns one reusable input/output tensor, so concurrent
// requests must not run the same session at once. The mutex serializes access
// per model while still allowing different models to run in parallel.
func runInference(ms *ModelSession, features []float32) ([]float32, error) {
	ms.mu.Lock()
	copy(ms.InputTensor.GetData(), features)

	if err := ms.Session.Run(); err != nil {
		ms.mu.Unlock()
		return nil, fmt.Errorf("model run failed: %w", err)
	}

	// Copy output before releasing the lock (the tensor is reused next call).
	output := make([]float32, len(ms.OutputTensor.GetData()))
	copy(output, ms.OutputTensor.GetData())
	ms.mu.Unlock()

	return softmax(output), nil
}

func averageModelProbabilities(results [][]float32, sessions []*ModelSession) ([]float32, error) {
	if len(results) == 0 || len(results) != len(sessions) {
		return nil, fmt.Errorf("probability/model count mismatch")
	}
	averaged := make([]float32, 6)
	for i, probs := range results {
		if len(probs) != len(averaged) {
			return nil, fmt.Errorf("model %d returned %d classes", i, len(probs))
		}
		for j, value := range probs {
			averaged[j] += sessions[i].Weight * value
		}
	}
	return averaged, nil
}

// Run all bundle models concurrently and combine their probabilities.
func runEnsembleInference(sessions []*ModelSession, features []float32) ([]float32, error) {
	results := make([][]float32, len(sessions))
	errs := make([]error, len(sessions))
	var wg sync.WaitGroup

	// Run each model concurrently
	for i := range sessions {
		wg.Add(1)
		go func(idx int) {
			defer wg.Done()
			probs, err := runInference(sessions[idx], features)
			if err != nil {
				errs[idx] = err
				return
			}
			results[idx] = probs
		}(i)
	}
	wg.Wait()

	for _, err := range errs {
		if err != nil {
			return nil, err
		}
	}

	return averageModelProbabilities(results, sessions)
}

func daysSinceLastFight(lastDate string, asOf time.Time) float64 {
	if strings.TrimSpace(lastDate) == "" {
		return 0
	}
	parsed, err := time.Parse("2006-01-02", strings.TrimSpace(lastDate))
	if err != nil {
		return 0
	}
	current := time.Date(asOf.Year(), asOf.Month(), asOf.Day(), 0, 0, 0, 0, time.UTC)
	last := time.Date(parsed.Year(), parsed.Month(), parsed.Day(), 0, 0, 0, 0, time.UTC)
	days := current.Sub(last).Hours() / 24
	if days < 0 {
		return 0
	}
	return days
}

func stanceFlag(stance, wanted string) float64 {
	return float64(boolToInt(strings.Contains(strings.ToLower(stance), strings.ToLower(wanted))))
}

func boolToInt(value bool) int {
	if value {
		return 1
	}
	return 0
}

func weightContextFlags(weightClass string) map[string]float64 {
	text := strings.ToLower(strings.ReplaceAll(weightClass, "-", " "))
	return map[string]float64{
		"IsFlyweight":        float64(boolToInt(strings.Contains(text, "flyweight") && !strings.Contains(text, "light heavyweight"))),
		"IsBantamweight":     float64(boolToInt(strings.Contains(text, "bantamweight"))),
		"IsFeatherweight":    float64(boolToInt(strings.Contains(text, "featherweight"))),
		"IsLightweight":      float64(boolToInt(strings.Contains(text, "lightweight"))),
		"IsWelterweight":     float64(boolToInt(strings.Contains(text, "welterweight"))),
		"IsMiddleweight":     float64(boolToInt(strings.Contains(text, "middleweight") && !strings.Contains(text, "light"))),
		"IsLightHeavyweight": float64(boolToInt(strings.Contains(text, "light heavyweight"))),
		"IsHeavyweight":      float64(boolToInt(strings.Contains(text, "heavyweight") && !strings.Contains(text, "light"))),
		"IsStrawweight":      float64(boolToInt(strings.Contains(text, "strawweight"))),
		"IsCatchweight":      float64(boolToInt(strings.Contains(text, "catchweight") || strings.Contains(text, "catch weight"))),
		"IsOpenweight":       float64(boolToInt(strings.Contains(text, "openweight") || strings.Contains(text, "open weight"))),
	}
}

type BoutContext struct {
	TitleBout      bool
	NumberOfRounds float64
	WeightClass    string
}

// Function to calculate features given our fighter data.
func calculateFeatures(red, blue *Fighter, meta *ScalerMetadata) []float32 {
	return calculateFeaturesAt(red, blue, meta, time.Now(), BoutContext{
		WeightClass: red.WeightClass,
	})
}

func calculateFeaturesAt(red, blue *Fighter, meta *ScalerMetadata, asOf time.Time, context BoutContext) []float32 {
	features := make([]float32, len(meta.SavedOrder))
	redDays := daysSinceLastFight(red.LastFightDate, asOf)
	blueDays := daysSinceLastFight(blue.LastFightDate, asOf)
	weightClass := context.WeightClass
	if weightClass == "" {
		weightClass = red.WeightClass
	}
	weightFlags := weightContextFlags(weightClass)
	rounds := context.NumberOfRounds
	if rounds <= 0 {
		if context.TitleBout {
			rounds = 5
		} else {
			rounds = 3
		}
	}
	redOrthodox := stanceFlag(red.Stance, "orthodox")
	blueOrthodox := stanceFlag(blue.Stance, "orthodox")
	redSouthpaw := stanceFlag(red.Stance, "southpaw")
	blueSouthpaw := stanceFlag(blue.Stance, "southpaw")
	redSwitch := stanceFlag(red.Stance, "switch")
	blueSwitch := stanceFlag(blue.Stance, "switch")

	rawStats := map[string]float64{
		"RedWinPct":                     red.WinPct,
		"BlueWinPct":                    blue.WinPct,
		"WinPctDif":                     red.WinPct - blue.WinPct,
		"RedKoPct":                      red.KoPct,
		"BlueKoPct":                     blue.KoPct,
		"KoPctDif":                      red.KoPct - blue.KoPct,
		"RedSubPct":                     red.SubPct,
		"BlueSubPct":                    blue.SubPct,
		"SubPctDif":                     red.SubPct - blue.SubPct,
		"RedDecPct":                     red.DecPct,
		"BlueDecPct":                    blue.DecPct,
		"DecPctDif":                     red.DecPct - blue.DecPct,
		"RedLossesByKO":                 float64(red.LossesByKO),
		"BlueLossesByKO":                float64(blue.LossesByKO),
		"LossesByKODif":                 float64(red.LossesByKO - blue.LossesByKO),
		"RedLossesBySub":                float64(red.LossesBySub),
		"BlueLossesBySub":               float64(blue.LossesBySub),
		"LossesBySubDif":                float64(red.LossesBySub - blue.LossesBySub),
		"RedLossesByDec":                float64(red.LossesByDec),
		"BlueLossesByDec":               float64(blue.LossesByDec),
		"LossesByDecDif":                float64(red.LossesByDec - blue.LossesByDec),
		"RedWeightLbs":                  float64(red.WeightLbs),
		"BlueWeightLbs":                 float64(blue.WeightLbs),
		"WeightLbsDif":                  float64(red.WeightLbs - blue.WeightLbs),
		"HeightDif":                     red.HeightCms - blue.HeightCms,
		"ReachDif":                      red.ReachCms - blue.ReachCms,
		"AgeDif":                        float64(red.Age - blue.Age),
		"RedAge":                        float64(red.Age),
		"BlueAge":                       float64(blue.Age),
		"SigStrDif":                     red.AvgSigStrLanded - blue.AvgSigStrLanded,
		"StrPctDif":                     red.AvgSigStrPct - blue.AvgSigStrPct,
		"TDDif":                         red.AvgTDLanded - blue.AvgTDLanded,
		"SubAttDif":                     red.AvgSubAtt - blue.AvgSubAtt,
		"RedAvgSigStrLanded":            red.AvgSigStrLanded,
		"BlueAvgSigStrLanded":           blue.AvgSigStrLanded,
		"RedAvgTDLanded":                red.AvgTDLanded,
		"BlueAvgTDLanded":               blue.AvgTDLanded,
		"RedAvgSigStrPct":               red.AvgSigStrPct,
		"BlueAvgSigStrPct":              blue.AvgSigStrPct,
		"RedAvgSubAtt":                  red.AvgSubAtt,
		"BlueAvgSubAtt":                 blue.AvgSubAtt,
		"SigStrAbsorbedDif":             red.SigStrAbsorbed - blue.SigStrAbsorbed,
		"RedSigStrAbsorbed":             red.SigStrAbsorbed,
		"BlueSigStrAbsorbed":            blue.SigStrAbsorbed,
		"AvgRoundsDif":                  red.AvgRounds - blue.AvgRounds,
		"RedAvgRounds":                  red.AvgRounds,
		"BlueAvgRounds":                 blue.AvgRounds,
		"EloDif":                        red.Elo - blue.Elo,
		"OpponentEloDif":                red.OpponentElo - blue.OpponentElo,
		"RedElo":                        red.Elo,
		"BlueElo":                       blue.Elo,
		"WinStreakDif":                  float64(red.CurrentWinStreak - blue.CurrentWinStreak),
		"RedCurrentWinStreak":           float64(red.CurrentWinStreak),
		"BlueCurrentWinStreak":          float64(blue.CurrentWinStreak),
		"RedFinishL5":                   float64(red.FinishL5),
		"BlueFinishL5":                  float64(blue.FinishL5),
		"FinishL5Dif":                   float64(red.FinishL5 - blue.FinishL5),
		"FinishPctDif":                  (float64(red.WinsByKO+red.WinsBySubmission) / math.Max(float64(red.Wins), 1)) - (float64(blue.WinsByKO+blue.WinsBySubmission) / math.Max(float64(blue.Wins), 1)),
		"RedDaysSinceLastFight":         redDays,
		"BlueDaysSinceLastFight":        blueDays,
		"DaysSinceLastFightDif":         redDays - blueDays,
		"RedExperience":                 float64(red.Experience),
		"BlueExperience":                float64(blue.Experience),
		"ExperienceDif":                 float64(red.Experience - blue.Experience),
		"RedTDAccuracy":                 red.TDAccuracy,
		"BlueTDAccuracy":                blue.TDAccuracy,
		"TDAccuracyDif":                 red.TDAccuracy - blue.TDAccuracy,
		"RedTDDefense":                  red.TDDefense,
		"BlueTDDefense":                 blue.TDDefense,
		"TDDefenseDif":                  red.TDDefense - blue.TDDefense,
		"RedSigStrDefense":              red.SigStrDefense,
		"BlueSigStrDefense":             blue.SigStrDefense,
		"SigStrDefenseDif":              red.SigStrDefense - blue.SigStrDefense,
		"RedAvgTDAttempted":             red.AvgTDAttempted,
		"BlueAvgTDAttempted":            blue.AvgTDAttempted,
		"TDAttemptedDif":                red.AvgTDAttempted - blue.AvgTDAttempted,
		"RedRecentWinPct":               red.RecentWinPct,
		"BlueRecentWinPct":              blue.RecentWinPct,
		"RecentWinPctDif":               red.RecentWinPct - blue.RecentWinPct,
		"RedRecentSigStrLanded":         red.RecentSigStrLanded,
		"BlueRecentSigStrLanded":        blue.RecentSigStrLanded,
		"RecentSigStrDif":               red.RecentSigStrLanded - blue.RecentSigStrLanded,
		"RedRecentSigStrPct":            red.RecentSigStrPct,
		"BlueRecentSigStrPct":           blue.RecentSigStrPct,
		"RecentSigStrPctDif":            red.RecentSigStrPct - blue.RecentSigStrPct,
		"RedRecentTDLanded":             red.RecentTDLanded,
		"BlueRecentTDLanded":            blue.RecentTDLanded,
		"RecentTDLandedDif":             red.RecentTDLanded - blue.RecentTDLanded,
		"RedRecentTDDefense":            red.RecentTDDefense,
		"BlueRecentTDDefense":           blue.RecentTDDefense,
		"RecentTDDefenseDif":            red.RecentTDDefense - blue.RecentTDDefense,
		"RedRecentSubAtt":               red.RecentSubAtt,
		"BlueRecentSubAtt":              blue.RecentSubAtt,
		"RecentSubAttDif":               red.RecentSubAtt - blue.RecentSubAtt,
		"RedRecentFinishPct":            red.RecentFinishPct,
		"BlueRecentFinishPct":           blue.RecentFinishPct,
		"RecentFinishPctDif":            red.RecentFinishPct - blue.RecentFinishPct,
		"RedRecentFightTime":            red.RecentFightTime,
		"BlueRecentFightTime":           blue.RecentFightTime,
		"RecentFightTimeDif":            red.RecentFightTime - blue.RecentFightTime,
		"IsTitleBout":                   float64(boolToInt(context.TitleBout)),
		"NumberOfRounds":                rounds,
		"IsFiveRoundBout":               float64(boolToInt(rounds >= 5)),
		"IsMaleBout":                    float64(boolToInt(strings.EqualFold(red.Gender, "MALE") && strings.EqualFold(blue.Gender, "MALE"))),
		"RedOrthodox":                   redOrthodox,
		"BlueOrthodox":                  blueOrthodox,
		"RedSouthpaw":                   redSouthpaw,
		"BlueSouthpaw":                  blueSouthpaw,
		"RedSwitch":                     redSwitch,
		"BlueSwitch":                    blueSwitch,
		"SameStance":                    float64(boolToInt((redOrthodox == 1 && blueOrthodox == 1) || (redSouthpaw == 1 && blueSouthpaw == 1) || (redSwitch == 1 && blueSwitch == 1))),
		"OppositeStance":                float64(boolToInt((redOrthodox == 1 && blueSouthpaw == 1) || (redSouthpaw == 1 && blueOrthodox == 1))),
		"RedKDLandedPer15":              red.KDLandedPer15,
		"BlueKDLandedPer15":             blue.KDLandedPer15,
		"RedKDAbsorbedPer15":            red.KDAbsorbedPer15,
		"BlueKDAbsorbedPer15":           blue.KDAbsorbedPer15,
		"RedRecentKDLandedPer15":        red.RecentKDLandedPer15,
		"BlueRecentKDLandedPer15":       blue.RecentKDLandedPer15,
		"RedRecentKDAbsorbedPer15":      red.RecentKDAbsorbedPer15,
		"BlueRecentKDAbsorbedPer15":     blue.RecentKDAbsorbedPer15,
		"RedKDHistoryFights":            float64(red.KDHistoryFights),
		"BlueKDHistoryFights":           float64(blue.KDHistoryFights),
		"RedControlForShare":            red.ControlForShare,
		"BlueControlForShare":           blue.ControlForShare,
		"RedControlAgainstShare":        red.ControlAgainstShare,
		"BlueControlAgainstShare":       blue.ControlAgainstShare,
		"RedRecentControlForShare":      red.RecentControlForShare,
		"BlueRecentControlForShare":     blue.RecentControlForShare,
		"RedRecentControlAgainstShare":  red.RecentControlAgainstShare,
		"BlueRecentControlAgainstShare": blue.RecentControlAgainstShare,
		"RedControlHistoryFights":       float64(red.ControlHistoryFights),
		"BlueControlHistoryFights":      float64(blue.ControlHistoryFights),
	}
	for name, value := range weightFlags {
		rawStats[name] = value
	}

	// From our metadata, calculate scaled values and add to our features slice
	for i, name := range meta.SavedOrder {
		rawValue, ok := rawStats[name]
		if !ok {
			panic(fmt.Sprintf("missing raw feature %s", name))
		}
		mean := meta.Means[name]
		std := meta.Stds[name]

		features[i] = float32((rawValue - mean) / std)
	}

	return features
}

func main() {
	// Structured JSON logging (plays well with Cloud Run log ingestion).
	slog.SetDefault(slog.New(slog.NewJSONHandler(os.Stdout, &slog.HandlerOptions{Level: slog.LevelInfo})))

	// Initialize router and context
	router := gin.Default()

	// CORS configuration to allow our frontend
	// to communicate with our backend
	router.Use(cors.New(cors.Config{
		AllowOrigins: []string{
			"http://localhost:5174",
			"https://mma-predictor.vercel.app",
			"https://ufc.brendandesjardins.fyi",
		},
		AllowMethods:     []string{"GET", "POST", "OPTIONS"},
		AllowHeaders:     []string{"Content-Type", "Authorization"},
		ExposeHeaders:    []string{"Content-Length"},
		AllowCredentials: true,
	}))

	ctx := context.Background()

	// Initialize redis client - redis used to minimize inference
	// time for common matchups
	rdb := redis.NewClient(&redis.Options{
		Addr:     os.Getenv("REDIS_URL"),
		Password: os.Getenv("REDIS_PASSWORD"),
		DB:       0,
	})

	if err := rdb.Ping(ctx).Err(); err != nil {
		panic(fmt.Sprintf("Failed to connect to Redis: %v", err))
	}

	bundle := servingBundle()
	dbChan := make(chan *pgxpool.Pool, 1)
	onnxChan := make(chan []*ModelSession, 1)
	scalerChan := make(chan *ScalerMetadata, 1)

	var db *pgxpool.Pool
	var onnxSessions []*ModelSession
	var scalerMeta *ScalerMetadata

	go func() {
		dbChan <- initPostgres(ctx)
	}()

	go func() {
		onnxChan <- initAllModels(ctx, bundle, len(finalFeatures))
	}()

	go func() {
		scalerChan <- loadScalerFromGCS(ctx, bundle)
	}()

	db = <-dbChan
	onnxSessions = <-onnxChan
	scalerMeta = <-scalerChan

	router.GET("/", func(c *gin.Context) {
		c.JSON(http.StatusOK, gin.H{"message": "Welcome to the UFC Predictions API"})
	})

	// Lightweight liveness probe for Cloud Run / uptime checks.
	router.GET("/healthz", func(c *gin.Context) {
		c.JSON(http.StatusOK, gin.H{"status": "ok"})
	})

	// Endpoint for /predict - returns an ensemble prediction for a matchup
	router.POST("/predict", func(c *gin.Context) {
		// Struct binding red and blue fighters from context
		var req struct {
			RedFighter     string  `json:"red_fighter" binding:"required"`
			BlueFighter    string  `json:"blue_fighter" binding:"required"`
			EventDate      string  `json:"event_date"`
			TitleBout      bool    `json:"title_bout"`
			NumberOfRounds float64 `json:"number_of_rounds"`
			WeightClass    string  `json:"weight_class"`
		}
		if err := c.ShouldBindJSON(&req); err != nil {
			c.JSON(http.StatusBadRequest, gin.H{"error": err.Error()})
			return
		}

		ctx := c.Request.Context()
		asOf := time.Now()
		if req.EventDate != "" {
			if parsed, err := time.Parse("2006-01-02", req.EventDate); err == nil {
				asOf = parsed
			}
		}
		cacheEventDate := asOf.Format("2006-01-02")

		// Check if prediction is cached in Redis
		cacheKey := fmt.Sprintf("%s:%s:%s:%s:%s:%t:%.0f:%s", scalerMeta.FeatureVersion, scalerMeta.ServingVersion, cacheEventDate, req.RedFighter, req.BlueFighter, req.TitleBout, req.NumberOfRounds, req.WeightClass)
		if cached, err := rdb.Get(ctx, cacheKey).Result(); err == nil {
			var result PredictionResult
			if json.Unmarshal([]byte(cached), &result) == nil {
				slog.Debug("prediction cache hit", "key", cacheKey)
				c.JSON(http.StatusOK, result)
				return
			}
		}

		// Concurrently fetch both fighter stats from Postgres
		redChan := make(chan *Fighter, 1)
		blueChan := make(chan *Fighter, 1)
		errChan := make(chan error, 2)

		go getFighterStats(ctx, db, req.RedFighter, redChan, errChan)
		go getFighterStats(ctx, db, req.BlueFighter, blueChan, errChan)

		// Collect results
		var red, blue *Fighter
		for received := 0; received < 2; {
			select {
			case f := <-redChan:
				red = f
				received++
			case b := <-blueChan:
				blue = b
				received++
			case err := <-errChan:
				c.JSON(http.StatusNotFound, gin.H{"error": err.Error()})
				return
			}
		}

		if scalerMeta.FeatureVersion == featureVersion &&
			(red.FeatureVersion != featureVersion || blue.FeatureVersion != featureVersion ||
				red.Experience < 1 || blue.Experience < 1) {
			c.JSON(http.StatusUnprocessableEntity, gin.H{"error": "both fighters need current UFC fight history"})
			return
		}

		// Engineer and scale features using pre-loaded scaler from GCS
		features := calculateFeaturesAt(red, blue, scalerMeta, asOf, BoutContext{
			TitleBout:      req.TitleBout,
			NumberOfRounds: req.NumberOfRounds,
			WeightClass:    req.WeightClass,
		})

		// Run ensemble inference: all models concurrently, then average
		ensembleProbs, err := runEnsembleInference(onnxSessions, features)
		if err != nil {
			slog.Error("inference failed", "key", cacheKey, "error", err)
			c.JSON(http.StatusInternalServerError, gin.H{"error": "prediction failed"})
			return
		}

		result := PredictionResult{
			RedKO: ensembleProbs[0], RedSub: ensembleProbs[1],
			RedDec: ensembleProbs[2],
			BlueKO: ensembleProbs[3], BlueSub: ensembleProbs[4],
			BlueDec: ensembleProbs[5],
		}

		// Store prediction result in Redis cache
		if jsonBytes, err := json.Marshal(result); err == nil {
			rdb.Set(ctx, cacheKey, jsonBytes, 6*time.Hour)
		}

		c.JSON(http.StatusOK, result)
	})

	// Endpoint for /upcoming - returns all upcoming fight predictions
	router.GET("/upcoming", func(c *gin.Context) {
		ctx := c.Request.Context()

		upcomingFights, err := queryFightCards(ctx, db, "upcoming")
		if err != nil {
			c.JSON(http.StatusInternalServerError, gin.H{"error": fmt.Sprintf("Failed to fetch upcoming fights: %v", err)})
			return
		}

		c.JSON(http.StatusOK, gin.H{"fights": upcomingFights})
	})

	// Endpoint for /previous - returns all previous fight predictions with results
	router.GET("/previous", func(c *gin.Context) {
		ctx := c.Request.Context()

		previousFights, err := queryFightCards(ctx, db, "previous")
		if err != nil {
			c.JSON(http.StatusInternalServerError, gin.H{"error": fmt.Sprintf("Failed to fetch previous fights: %v", err)})
			return
		}

		c.JSON(http.StatusOK, gin.H{"fights": previousFights})
	})

	port := os.Getenv("PORT")
	if port == "" {
		port = "8080" // Default for local
	}

	srv := &http.Server{
		Addr:    ":" + port,
		Handler: router,
	}

	// Serve in a goroutine so the main goroutine can wait for a shutdown signal.
	go func() {
		slog.Info("server listening", "port", port)
		if err := srv.ListenAndServe(); err != nil && err != http.ErrServerClosed {
			panic(fmt.Sprintf("server error: %v", err))
		}
	}()

	// Block until an interrupt/termination signal arrives (Cloud Run sends SIGTERM).
	quit := make(chan os.Signal, 1)
	signal.Notify(quit, os.Interrupt, syscall.SIGTERM)
	<-quit
	slog.Info("shutting down server")

	// Give in-flight requests up to 10s to finish, then release resources.
	shutdownCtx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()
	if err := srv.Shutdown(shutdownCtx); err != nil {
		slog.Error("forced shutdown", "error", err)
	}
	db.Close()
	if err := rdb.Close(); err != nil {
		slog.Error("closing redis client", "error", err)
	}
	slog.Info("server stopped")
}
