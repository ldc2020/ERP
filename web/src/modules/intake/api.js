import request from '@/utils/axios'

const base = '/api/intake'
const data = response => response.data.data

export const intakeApi = {
  status: () => request.get(`${base}/status`).then(data),
  list: params => request.get(`${base}/jobs`, { params }).then(data),
  get: (id, { silent = false } = {}) => request.get(`${base}/jobs/${id}`, { silent }).then(data),
  upload(files) {
    const form = new FormData()
    files.forEach(file => form.append('files', file, file.name))
    return request.post(`${base}/jobs`, form, { timeout: 120000 }).then(data)
  },
  manual() {
    const form = new FormData()
    form.append('manual', 'true')
    return request.post(`${base}/jobs`, form).then(data)
  },
  recognize: id => request.post(`${base}/jobs/${id}/recognize`).then(data),
  saveDraft: (id, draft) => request.put(`${base}/jobs/${id}/draft`, { draft }, { silent: true }).then(data),
  generate: (id, draft, confirm) => request.post(`${base}/jobs/${id}/generate`, { draft, confirm }, { timeout: 30000 }).then(response => response.data),
  cancel: id => request.delete(`${base}/jobs/${id}`).then(data),
  image: (jobId, imageId) => request.get(`${base}/jobs/${jobId}/images/${imageId}`, { responseType: 'blob', timeout: 30000 }).then(response => response.data),
  receiptSource: id => request.get(`${base}/receipts/${id}/source`, { silent: true }).then(data),
}
