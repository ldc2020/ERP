import request from '@/utils/axios'

const base = '/api/basedata'

export const listRecords = (entity, params) => request.get(`${base}/${entity}`, { params })
export const createRecord = (entity, body) => request.post(`${base}/${entity}`, body)
export const updateRecord = (entity, id, body) => request.put(`${base}/${entity}/${id}`, body)
export const deleteRecord = (entity, id) => request.delete(`${base}/${entity}/${id}`)
export const getOptions = () => request.get(`${base}/options`)
