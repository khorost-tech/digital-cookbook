package main

import (
	"context"
	"encoding/json"
	"errors"
	"io"
	"strings"

	v1 "github.com/authzed/authzed-go/proto/authzed/api/v1"
	"github.com/authzed/authzed-go/v1"
	"github.com/authzed/grpcutil"
	openfga "github.com/openfga/go-sdk"
	fga "github.com/openfga/go-sdk/client"
	"github.com/openfga/language/pkg/go/transformer"
	"google.golang.org/grpc"
	"google.golang.org/grpc/credentials/insecure"
)

// --- SpiceDB ---

type spice struct{ c *authzed.Client }

func newSpice() *spice {
	c, err := authzed.NewClient("spicedb:50051", grpcutil.WithInsecureBearerToken("stand-only-key"),
		grpc.WithTransportCredentials(insecure.NewCredentials()))
	must(err)
	return &spice{c}
}

func ref(s string) (*v1.ObjectReference, string) {
	typ, rest, _ := strings.Cut(s, ":")
	id, rel, _ := strings.Cut(rest, "#")
	return &v1.ObjectReference{ObjectType: typ, ObjectId: id}, rel
}

func relationship(t Tuple) *v1.Relationship {
	obj, _ := ref(t.Object)
	sub, rel := ref(t.Subject)
	return &v1.Relationship{Resource: obj, Relation: t.Relation, Subject: &v1.SubjectReference{Object: sub, OptionalRelation: rel}}
}

// write — пишет или удаляет кортежи пачками; возвращает ZedToken последней записи.
func (s *spice) write(ctx context.Context, ts []Tuple, op v1.RelationshipUpdate_Operation) *v1.ZedToken {
	var tok *v1.ZedToken
	for i := 0; i < len(ts); i += 500 {
		var ups []*v1.RelationshipUpdate
		for _, t := range ts[i:min(i+500, len(ts))] {
			ups = append(ups, &v1.RelationshipUpdate{Operation: op, Relationship: relationship(t)})
		}
		resp, err := s.c.WriteRelationships(ctx, &v1.WriteRelationshipsRequest{Updates: ups})
		must(err)
		tok = resp.WrittenAt
	}
	return tok
}

func (s *spice) check(ctx context.Context, user, perm, object string, cons *v1.Consistency) bool {
	obj, _ := ref(object)
	resp, err := s.c.CheckPermission(ctx, &v1.CheckPermissionRequest{Consistency: cons, Resource: obj, Permission: perm,
		Subject: &v1.SubjectReference{Object: &v1.ObjectReference{ObjectType: "user", ObjectId: user}}})
	must(err)
	return resp.Permissionship == v1.CheckPermissionResponse_PERMISSIONSHIP_HAS_PERMISSION
}

func (s *spice) lookup(ctx context.Context, user, perm, typ string) []string {
	return s.lookupWith(ctx, user, perm, typ, full())
}

func (s *spice) lookupWith(ctx context.Context, user, perm, typ string, cons *v1.Consistency) []string {
	stream, err := s.c.LookupResources(ctx, &v1.LookupResourcesRequest{Consistency: cons, ResourceObjectType: typ, Permission: perm,
		Subject: &v1.SubjectReference{Object: &v1.ObjectReference{ObjectType: "user", ObjectId: user}}})
	must(err)
	var ids []string
	for {
		r, err := stream.Recv()
		if errors.Is(err, io.EOF) {
			return ids
		}
		must(err)
		ids = append(ids, r.ResourceObjectId)
	}
}

func full() *v1.Consistency {
	return &v1.Consistency{Requirement: &v1.Consistency_FullyConsistent{FullyConsistent: true}}
}

func minimize() *v1.Consistency {
	return &v1.Consistency{Requirement: &v1.Consistency_MinimizeLatency{MinimizeLatency: true}}
}

func fresh(t *v1.ZedToken) *v1.Consistency {
	return &v1.Consistency{Requirement: &v1.Consistency_AtLeastAsFresh{AtLeastAsFresh: t}}
}

// --- OpenFGA ---

type openFGA struct{ c *fga.OpenFgaClient }

func newOpenFGA(ctx context.Context, name string) *openFGA {
	c, err := fga.NewSdkClient(&fga.ClientConfiguration{ApiUrl: "http://openfga:8080"})
	must(err)
	store, err := c.CreateStore(ctx).Body(fga.ClientCreateStoreRequest{Name: name}).Execute()
	must(err)
	must(c.SetStoreId(store.GetId()))
	js, err := transformer.TransformDSLToJSON(file("openfga.fga"))
	must(err)
	var model openfga.WriteAuthorizationModelRequest
	must(json.Unmarshal([]byte(js), &model))
	m, err := c.WriteAuthorizationModel(ctx).Body(model).Execute()
	must(err)
	must(c.SetAuthorizationModelId(m.GetAuthorizationModelId()))
	return &openFGA{c}
}

func (o *openFGA) write(ctx context.Context, ts []Tuple, del bool) {
	for i := 0; i < len(ts); i += 100 {
		var keys []fga.ClientTupleKey
		var dels []openfga.TupleKeyWithoutCondition
		for _, t := range ts[i:min(i+100, len(ts))] {
			if del {
				dels = append(dels, openfga.TupleKeyWithoutCondition{User: t.Subject, Relation: t.Relation, Object: t.Object})
			} else {
				keys = append(keys, fga.ClientTupleKey{User: t.Subject, Relation: t.Relation, Object: t.Object})
			}
		}
		_, err := o.c.Write(ctx).Body(fga.ClientWriteRequest{Writes: keys, Deletes: dels}).Execute()
		must(err)
	}
}

func (o *openFGA) check(ctx context.Context, user, rel, object string, pref openfga.ConsistencyPreference) bool {
	r, err := o.c.Check(ctx).Body(fga.ClientCheckRequest{User: "user:" + user, Relation: rel, Object: object}).
		Options(fga.ClientCheckOptions{Consistency: &pref}).Execute()
	must(err)
	return r.GetAllowed()
}

func (o *openFGA) listObjects(ctx context.Context, user, rel, typ string) []string {
	r, err := o.c.ListObjects(ctx).Body(fga.ClientListObjectsRequest{User: "user:" + user, Relation: rel, Type: typ}).Execute()
	must(err)
	return r.GetObjects()
}
