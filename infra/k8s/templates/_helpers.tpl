{{- define "relay.runtime" -}}
image: {{ .Values.image | quote }}
imagePullPolicy: IfNotPresent
envFrom:
  - secretRef:
      name: {{ .Values.runtimeSecret }}
env:
  - { name: RELAY_MODE, value: production }
  - { name: RELAY_HOST, value: {{ .Values.host | quote }} }
  - { name: AWS_EC2_METADATA_DISABLED, value: "true" }
securityContext:
  runAsNonRoot: true
  runAsUser: 10001
  readOnlyRootFilesystem: true
  allowPrivilegeEscalation: false
  capabilities: { drop: ["ALL"] }
  seccompProfile: { type: RuntimeDefault }
resources:
  requests: { cpu: 200m, memory: 384Mi }
  limits: { cpu: "2", memory: 1Gi }
volumeMounts:
  - { name: tmp, mountPath: /tmp }
{{- end -}}
