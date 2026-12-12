import {getStore} from '@netlify/blobs';
import {dispatch} from '../../hosted.mjs';
export const config = {path:'/api/*'};
export default async function handler(request,context){
  const store=getStore({name:'incident-desk',consistency:'strong'});
  try {
    return await dispatch(request, store, process.env, context.ip);
  } catch (err) {
    return Response.json({error:err.status ? err.message : 'Service unavailable. Retry shortly.'},
      {status:err.status||503, headers:{'Cache-Control':'no-store'}});
  }
}
