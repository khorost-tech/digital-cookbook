package main

import (
	"fmt"
	"net/http"
	"strings"
	"time"

	"github.com/go-openapi/strfmt"
	"github.com/weaviate/weaviate-go-client/v5/weaviate"
	"github.com/weaviate/weaviate-go-client/v5/weaviate/graphql"
	"github.com/weaviate/weaviate-go-client/v5/weaviate/grpc"
	"github.com/weaviate/weaviate/entities/models"
)

func wv() *weaviate.Client {
	c, err := weaviate.NewClient(weaviate.Config{Host: "weaviate:8080", Scheme: "http",
		GrpcConfig: &grpc.Config{Host: "weaviate:50051"}, ConnectionClient: &http.Client{Timeout: 10 * time.Minute}})
	must(err)
	return c
}

func className(corpus string) string { return strings.ToUpper(corpus[:1]) + corpus[1:] }

// loadWeaviate — класс с текстом (BM25, токенизация word, стоп-слова en) и
// вектором в индексе flat — точный перебор, как в PostgreSQL.
func loadWeaviate(c *corpusData) map[string]any {
	cl := wv()
	name := className(c.name)
	if ok, _ := cl.Schema().ClassExistenceChecker().WithClassName(name).Do(ctx); ok {
		res, err := cl.GraphQL().Aggregate().WithClassName(name).WithFields(graphql.Field{Name: "meta", Fields: []graphql.Field{{Name: "count"}}}).Do(ctx)
		must(err)
		cnt := res.Data["Aggregate"].(map[string]any)[name].([]any)[0].(map[string]any)["meta"].(map[string]any)["count"].(float64)
		if int(cnt) == len(c.ids) {
			return map[string]any{"objects": int(cnt), "loaded": false}
		}
		must(cl.Schema().ClassDeleter().WithClassName(name).Do(ctx))
	}
	must(cl.Schema().ClassCreator().WithClass(&models.Class{
		Class: name, Vectorizer: "none", VectorIndexType: "flat",
		VectorIndexConfig: map[string]any{"distance": "dot"},
		Properties: []*models.Property{
			{Name: "did", DataType: []string{"text"}, Tokenization: "field", IndexSearchable: ptr(false)},
			{Name: "body", DataType: []string{"text"}, Tokenization: "word"},
		},
	}).Do(ctx))
	start := time.Now()
	for i := 0; i < len(c.ids); i += 1000 {
		j := min(i+1000, len(c.ids))
		objs := make([]*models.Object, 0, j-i)
		for x := i; x < j; x++ {
			objs = append(objs, &models.Object{Class: name, ID: strfmt.UUID(fmt.Sprintf("00000000-0000-0000-0000-%012d", x)),
				Vector: c.vecs[x], Properties: map[string]any{"did": c.ids[x], "body": c.texts[x]}})
		}
		res, err := cl.Batch().ObjectsBatcher().WithObjects(objs...).Do(ctx)
		must(err)
		for _, r := range res {
			if r.Result != nil && r.Result.Errors != nil {
				must(fmt.Errorf("weaviate batch: %v", r.Result.Errors.Error[0].Message))
			}
		}
	}
	return map[string]any{"objects": len(c.ids), "loaded": true, "load_s": round(time.Since(start).Seconds(), 1)}
}

func ptr[T any](v T) *T { return &v }

func runWeaviate(c *corpusData, method string) map[string][]string {
	cl := wv()
	name := className(c.name)
	out := map[string][]string{}
	for i, q := range c.qids {
		g := cl.GraphQL().Get().WithClassName(name).WithFields(graphql.Field{Name: "did"}).WithLimit(depth)
		switch method {
		case "wv-bm25":
			g = g.WithBM25(cl.GraphQL().Bm25ArgBuilder().WithQuery(c.qtexts[i]).WithProperties("body"))
		case "wv-vector":
			g = g.WithNearVector(cl.GraphQL().NearVectorArgBuilder().WithVector(c.qvecs[i]))
		case "wv-hybrid-rsf", "wv-hybrid-rrf":
			ft := graphql.RelativeScore
			if method == "wv-hybrid-rrf" {
				ft = graphql.Ranked
			}
			g = g.WithHybrid(cl.GraphQL().HybridArgumentBuilder().WithQuery(c.qtexts[i]).WithVector(c.qvecs[i]).
				WithAlpha(0.5).WithProperties([]string{"body"}).WithFusionType(ft))
		default:
			must(fmt.Errorf("метод %q", method))
		}
		resp, err := g.Do(ctx)
		must(err)
		if len(resp.Errors) > 0 {
			must(fmt.Errorf("weaviate: %s", resp.Errors[0].Message))
		}
		for _, it := range resp.Data["Get"].(map[string]any)[name].([]any) {
			out[q] = append(out[q], it.(map[string]any)["did"].(string))
		}
	}
	return out
}
