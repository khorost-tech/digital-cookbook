package main

import (
	"math/rand"
	"sort"
)

// bootstrap — парный bootstrap по запросам: разница nDCG@10 прогонов A и B,
// пересчитанная на n выборках запросов с возвращением (seed 17). Интервал —
// 2,5 и 97,5 перцентили; доля выборок, где A не лучше B.
func bootstrap(c *corpusData, a, b string, n int) map[string]any {
	ra, rb := readRun(c.name+"-"+a), readRun(c.name+"-"+b)
	var diff []float64
	for _, q := range c.qids {
		rel, ok := c.qrels[q]
		if !ok {
			continue
		}
		diff = append(diff, ndcg(ra[q], rel, 10)-ndcg(rb[q], rel, 10))
	}
	mean := func(xs []float64) float64 {
		var s float64
		for _, x := range xs {
			s += x
		}
		return s / float64(len(xs))
	}
	r := rand.New(rand.NewSource(17))
	means := make([]float64, n)
	sample := make([]float64, len(diff))
	notBetter := 0
	for i := range means {
		for j := range sample {
			sample[j] = diff[r.Intn(len(diff))]
		}
		means[i] = mean(sample)
		if means[i] <= 0 {
			notBetter++
		}
	}
	sort.Float64s(means)
	wins, losses := 0, 0
	for _, d := range diff {
		if d > 0 {
			wins++
		} else if d < 0 {
			losses++
		}
	}
	return map[string]any{"cmd": "bootstrap", "corpus": c.name, "a": a, "b": b, "queries": len(diff), "resamples": n,
		"mean_diff": round(mean(diff), 6), "ci_low": round(means[n*25/1000], 6), "ci_high": round(means[n*975/1000], 6),
		"share_not_better": round(float64(notBetter)/float64(n), 4), "a_wins": wins, "b_wins": losses}
}
