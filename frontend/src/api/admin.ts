import { api } from './index';

export interface InvitationCreated {
  id: number;
  plainToken: string;
  expiresAt: string;
}

export interface InvitationListItem {
  id: number;
  createdAt: string;
  expiresAt: string;
  used: boolean;
  usedAt: string | null;
  usedBy: number | null;
}

export interface MetricDefinition {
  code: string;
  dictionaryId: string;
  nationalCode: string | null;
  standardName: string;
  standardUnit: string | null;
  reportType: string;
  comparabilityNote: string | null;
  sortOrder: number;
}

export interface MetricAlias {
  id: number;
  alias: string;
  requiredUnit: string | null;
}

export interface MetricDefinitionDetail extends MetricDefinition {
  aliases: MetricAlias[];
}

export interface AddAliasPayload {
  alias: string;
  requiredUnit?: string | null;
}

export const adminApi = {
  async createInvitation(validDays: number): Promise<InvitationCreated> {
    const { data } = await api.post<InvitationCreated>('/admin/invitations', { validDays });
    return data;
  },

  async listInvitations(): Promise<InvitationListItem[]> {
    const { data } = await api.get<InvitationListItem[]>('/admin/invitations');
    return data;
  },

  async disableInvitation(id: number): Promise<void> {
    await api.delete(`/admin/invitations/${id}`);
  },

  async listMetrics(): Promise<MetricDefinition[]> {
    const { data } = await api.get<MetricDefinition[]>('/admin/metric-dictionary');
    return data;
  },

  async getMetricDetail(code: string): Promise<MetricDefinitionDetail> {
    const { data } = await api.get<MetricDefinitionDetail>(`/admin/metric-dictionary/${encodeURIComponent(code)}`);
    return data;
  },

  async addAlias(code: string, payload: AddAliasPayload): Promise<MetricAlias> {
    const { data } = await api.post<MetricAlias>(
      `/admin/metric-dictionary/${encodeURIComponent(code)}/aliases`,
      payload,
    );
    return data;
  },

  async deleteAlias(code: string, aliasId: number): Promise<void> {
    await api.delete(`/admin/metric-dictionary/${encodeURIComponent(code)}/aliases/${aliasId}`);
  },
};
