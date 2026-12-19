{{- define "fr.fullname" -}}
{{- if contains .Chart.Name .Release.Name -}}{{ .Release.Name | trunc 50 | trimSuffix "-" }}
{{- else -}}{{ printf "%s-%s" .Release.Name .Chart.Name | trunc 50 | trimSuffix "-" }}{{- end -}}
{{- end -}}

{{- define "fr.labels" -}}
app.kubernetes.io/name: {{ .Chart.Name }}
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
helm.sh/chart: {{ printf "%s-%s" .Chart.Name .Chart.Version }}
{{- end -}}

{{- define "fr.selector" -}}
app.kubernetes.io/name: {{ .root.Chart.Name }}
app.kubernetes.io/instance: {{ .root.Release.Name }}
app.kubernetes.io/component: {{ .component }}
{{- end -}}

{{- define "fr.secretName" -}}
{{- default (printf "%s-secrets" (include "fr.fullname" .)) .Values.secrets.existingSecret -}}
{{- end -}}

{{- define "fr.apiImage" -}}
{{ .Values.api.image.repository }}:{{ default .Chart.AppVersion .Values.api.image.tag }}
{{- end -}}

{{- define "fr.webImage" -}}
{{ .Values.web.image.repository }}:{{ default .Chart.AppVersion .Values.web.image.tag }}
{{- end -}}

{{/* Environment shared by the API and the seed job. */}}
{{- define "fr.apiEnv" -}}
- name: ENVIRONMENT
  value: production
- name: DATABASE_URL
  valueFrom: {secretKeyRef: {name: {{ include "fr.secretName" . }}, key: DATABASE_URL}}
- name: JWT_SECRET
  valueFrom: {secretKeyRef: {name: {{ include "fr.secretName" . }}, key: JWT_SECRET}}
- name: ANTHROPIC_API_KEY
  valueFrom: {secretKeyRef: {name: {{ include "fr.secretName" . }}, key: ANTHROPIC_API_KEY, optional: true}}
- name: CORS_ORIGINS
  value: {{ toJson .Values.api.corsOrigins | quote }}
- name: DATASET_ROOT
  value: /app/data/foundry
{{- range $k, $v := .Values.api.env }}
- name: {{ $k }}
  value: {{ $v | quote }}
{{- end }}
{{- end -}}
