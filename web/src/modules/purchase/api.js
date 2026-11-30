import request from '@/utils/axios'

const base = '/api/purchase/receipts'

export const listReceipts = params => request.get(base, { params })
export const pendingReceipts = () => request.get(`${base}/pending`, { silent: true })
export const getReceipt = id => request.get(`${base}/${id}`)
export const createReceipt = body => request.post(base, body)
export const updateReceipt = (id, body) => request.put(`${base}/${id}`, body)
export const deleteReceipt = id => request.delete(`${base}/${id}`)
export const confirmReceipt = id => request.post(`${base}/${id}/confirm`)
export const reverseReceipt = (id, reason) => request.post(`${base}/${id}/reverse`, { reason })
