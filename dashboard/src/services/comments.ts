/**
 * Comment Sentinel — Instagram comment moderation API client.
 * Reuses the shared axios instance (baseURL already includes /admin).
 */
import api from './api';

export type CommentStatus = 'pending' | 'kept' | 'hidden' | 'deleted' | 'review';
export type CommentRiskCategory =
  | 'brand_tag' | 'legal_threat' | 'defamation' | 'spam'
  | 'abuse' | 'lead' | 'fan' | 'safe' | 'unsure';

export interface Comment {
  id: string;
  channel_id: string;
  ig_media_id: string;
  ig_comment_id: string;
  parent_ig_comment_id: string | null;
  is_reply: boolean;
  author_ig_id: string | null;
  author_username: string | null;
  text: string;
  media_permalink: string | null;
  status: CommentStatus;
  risk_category: CommentRiskCategory | null;
  action_taken: string | null;
  classified_by: string | null;
  confidence: number | null;
  contains_brand_tag: boolean;
  brand_or_entity: string | null;
  llm_reason: string | null;
  comment_created_time: string | null;
  moderated_at: string | null;
  created_at: string | null;
}

export interface CommentList {
  items: Comment[];
  total: number;
  limit: number;
  offset: number;
}

export interface CommentStats {
  by_status: Record<string, number>;
  by_risk: Record<string, number>;
  total: number;
}

export interface CommentFilters {
  status?: string;
  risk_category?: string;
  q?: string;
  limit?: number;
  offset?: number;
}

export type CommentAction = 'delete' | 'hide' | 'unhide' | 'keep';

export async function getComments(f: CommentFilters = {}): Promise<CommentList> {
  const params: Record<string, string | number> = {
    limit: f.limit ?? 50,
    offset: f.offset ?? 0,
  };
  if (f.status) params.status = f.status;
  if (f.risk_category) params.risk_category = f.risk_category;
  if (f.q) params.q = f.q;
  const { data } = await api.get('/comments', { params });
  return data;
}

export async function getCommentStats(): Promise<CommentStats> {
  const { data } = await api.get('/comments/stats');
  return data;
}

export async function getDenylist(): Promise<string[]> {
  const { data } = await api.get('/comments/denylist');
  return data.handles ?? [];
}

export async function setDenylist(handles: string[]): Promise<string[]> {
  const { data } = await api.put('/comments/denylist', { handles });
  return data.handles ?? [];
}

export async function moderateComment(id: string, action: CommentAction): Promise<Comment> {
  const { data } = await api.post(`/comments/${id}/action`, { action });
  return data;
}
