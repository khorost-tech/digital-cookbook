package main

import (
	"math"
	"sort"
)

// ndcg — nDCG@k, как в trec_eval (ndcg_cut): выигрыш = оценка разметки,
// дисконт log2(место + 1), идеальный порядок — по разметке запроса.
func ndcg(ranked []string, rel map[string]int, k int) float64 {
	var dcg float64
	for i, d := range ranked {
		if i == k {
			break
		}
		if g := rel[d]; g > 0 {
			dcg += float64(g) / math.Log2(float64(i+2))
		}
	}
	var gains []int
	for _, g := range rel {
		if g > 0 {
			gains = append(gains, g)
		}
	}
	sort.Sort(sort.Reverse(sort.IntSlice(gains)))
	var idcg float64
	for i, g := range gains {
		if i == k {
			break
		}
		idcg += float64(g) / math.Log2(float64(i+2))
	}
	if idcg == 0 {
		return 0
	}
	return dcg / idcg
}

// recallAt — доля размеченных релевантных документов в первых k.
func recallAt(ranked []string, rel map[string]int, k int) float64 {
	total := 0
	for _, g := range rel {
		if g > 0 {
			total++
		}
	}
	if total == 0 {
		return 0
	}
	hit := 0
	for i, d := range ranked {
		if i == k {
			break
		}
		if rel[d] > 0 {
			hit++
		}
	}
	return float64(hit) / float64(total)
}

// rrf — Reciprocal Rank Fusion: скор документа — сумма 1/(k + место) по спискам.
// При равенстве — меньший номер строки (строки в списках — номера документов).
func rrf(lists [][]int, k, limit int) []int {
	score := map[int]float64{}
	for _, l := range lists {
		for i, d := range l {
			score[d] += 1 / float64(k+i+1)
		}
	}
	out := make([]int, 0, len(score))
	for d := range score {
		out = append(out, d)
	}
	sort.Slice(out, func(a, b int) bool {
		if score[out[a]] != score[out[b]] {
			return score[out[a]] > score[out[b]]
		}
		return out[a] < out[b]
	})
	if len(out) > limit {
		out = out[:limit]
	}
	return out
}
