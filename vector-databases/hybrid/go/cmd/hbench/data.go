package main

import (
	"bufio"
	"encoding/json"
	"os"
	"path/filepath"
	"strconv"
	"strings"

	"vdb/hybrid/vec"
)

// corpusData — тексты и векторы корпуса стенда dataset.
type corpusData struct {
	name    string
	ids     []string // id BEIR документов, в порядке строк corpus.f32
	texts   []string // title + text
	vecs    [][]float32
	qids    []string // тестовые запросы, которые меряем
	qtexts  []string
	qvecs   [][]float32
	qrels   map[string]map[string]int
	rowByID map[string]int
}

// readLines — строки файла без \r: разметка BEIR (qrels/*.tsv) записана с
// переводами строк \r\n.
func readLines(path string) []string {
	b, err := os.ReadFile(path)
	must(err)
	lines := strings.Split(strings.TrimRight(string(b), "\r\n"), "\n")
	for i, l := range lines {
		lines[i] = strings.TrimRight(l, "\r")
	}
	return lines
}

// loadCorpus — для quora берутся запросы истины стенда dataset (первые limit),
// для fiqa — все тестовые запросы.
func loadCorpus(name string, withDocs bool, limit int) *corpusData {
	root := filepath.Join(*dataDir, name)
	c := &corpusData{name: name, qrels: map[string]map[string]int{}}
	c.ids = readLines(filepath.Join(root, "corpus.ids"))
	if withDocs {
		texts := map[string]string{}
		f, err := os.Open(filepath.Join(root, "corpus.jsonl"))
		must(err)
		sc := bufio.NewScanner(f)
		sc.Buffer(make([]byte, 1<<20), 1<<24)
		for sc.Scan() {
			var d struct {
				ID    string `json:"_id"`
				Title string `json:"title"`
				Text  string `json:"text"`
			}
			must(json.Unmarshal(sc.Bytes(), &d))
			texts[d.ID] = strings.TrimSpace(d.Title + " " + d.Text)
		}
		f.Close()
		for _, id := range c.ids {
			c.texts = append(c.texts, texts[id])
		}
		var err2 error
		c.vecs, err2 = vec.ReadF32(filepath.Join(root, "corpus.f32"), 0)
		must(err2)
	}
	allQ := readLines(filepath.Join(root, "queries.ids"))
	qv, err := vec.ReadF32(filepath.Join(root, "queries.f32"), 0)
	must(err)
	rows := make([]int, len(allQ))
	for i := range rows {
		rows[i] = i
	}
	if name == "quora" {
		gt, err := vec.ReadGT(root, 100)
		must(err)
		rows = gt.Rows
	}
	if limit > 0 && limit < len(rows) {
		rows = rows[:limit]
	}
	qtext := map[string]string{}
	f, err := os.Open(filepath.Join(root, "queries.jsonl"))
	must(err)
	sc := bufio.NewScanner(f)
	for sc.Scan() {
		var q struct {
			ID   string `json:"_id"`
			Text string `json:"text"`
		}
		must(json.Unmarshal(sc.Bytes(), &q))
		qtext[q.ID] = q.Text
	}
	f.Close()
	for _, r := range rows {
		c.qids = append(c.qids, allQ[r])
		c.qtexts = append(c.qtexts, qtext[allQ[r]])
		c.qvecs = append(c.qvecs, qv[r])
	}
	for i, line := range readLines(filepath.Join(root, "qrels", "test.tsv")) {
		if i == 0 {
			continue
		}
		p := strings.Split(line, "\t")
		s, err := strconv.Atoi(p[2])
		must(err)
		if c.qrels[p[0]] == nil {
			c.qrels[p[0]] = map[string]int{}
		}
		c.qrels[p[0]][p[1]] = s
	}
	return c
}
