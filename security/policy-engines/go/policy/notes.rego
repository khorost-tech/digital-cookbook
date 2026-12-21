# Политика доступа к заметкам. Роль — из данных движка (data.roles),
# атрибуты субъекта и ресурса и час — из input.
package notes

default allow := false

role := data.roles[input.subject.id]

deny contains "другой арендатор" if input.subject.tenant != input.resource.tenant

deny contains "правка вне рабочих часов" if {
	input.action == "edit"
	not working_hours
}

working_hours if {
	input.hour >= 9
	input.hour < 19
}

allow if {
	count(deny) == 0
	permit
}

permit if {
	input.action == "read"
	input.resource.owner == input.subject.id
}

permit if {
	input.action == "read"
	role == "admin"
}

permit if {
	input.action == "edit"
	input.resource.owner == input.subject.id
}

permit if {
	input.action == "edit"
	role == "editor"
	input.subject.dept == input.resource.dept
}

permit if {
	input.action == "delete"
	role == "admin"
}
