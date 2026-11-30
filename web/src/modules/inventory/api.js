import request from '@/utils/axios'

const base = '/api/inventory'

export const getBalances = params => request.get(`${base}/balances`, { params })
export const getLedger = params => request.get(`${base}/ledger`, { params })
export const listOpenings = params => request.get(`${base}/openings`, { params })
export const getOpening = id => request.get(`${base}/openings/${id}`)
export const createOpening = body => request.post(`${base}/openings`, body)
export const updateOpening = (id, body) => request.put(`${base}/openings/${id}`, body)
export const deleteOpening = id => request.delete(`${base}/openings/${id}`)
export const confirmOpening = id => request.post(`${base}/openings/${id}/confirm`)
