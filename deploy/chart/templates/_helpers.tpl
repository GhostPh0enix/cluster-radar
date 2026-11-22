{{/* Common labels. Called with (dict "name" <component name> "root" $). */}}
{{- define "cr.labels" -}}
app.kubernetes.io/name: {{ .name }}
app.kubernetes.io/part-of: cluster-radar
app.kubernetes.io/instance: {{ .root.Release.Name }}
app.kubernetes.io/managed-by: {{ .root.Release.Service }}
helm.sh/chart: {{ .root.Chart.Name }}-{{ .root.Chart.Version | replace "+" "_" }}
{{- end }}

{{- define "cr.selector" -}}
app.kubernetes.io/name: {{ .name }}
app.kubernetes.io/part-of: cluster-radar
{{- end }}

{{/* <global.imageRegistry>/<component.image>:<component.tag | global.imageTag>. Called with (dict "c" <component> "root" $). */}}
{{- define "cr.image" -}}
{{- $c := .c -}}
{{- $g := .root.Values.global -}}
{{- printf "%s/%s:%s" $g.imageRegistry $c.image (toString (default $g.imageTag $c.tag)) -}}
{{- end }}
