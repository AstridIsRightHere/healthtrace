package com.healthtrace.indicator.service;

import com.healthtrace.account.api.admin.MetricDictionaryAdminController;
import com.healthtrace.common.web.ApiException;
import com.healthtrace.common.web.ErrorCode;
import com.healthtrace.indicator.domain.MetricAlias;
import com.healthtrace.indicator.domain.MetricDefinition;
import com.healthtrace.indicator.mapper.MetricDefinitionMapper;
import com.healthtrace.rights.audit.AuditAction;
import com.healthtrace.rights.audit.AuditService;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.util.List;
import java.util.Locale;

/**
 * 管理员：指标字典查询与别名维护（FR-018）。
 * <p>新增别名的规范化规则与 ObservationMapper.assignMetricDefinitions 一致：
 * 去掉首尾空白与半角/全角空格、全角％转半角、转大写；规范化结果全表唯一。</p>
 */
@Service
public class MetricDictionaryAdminService {

    public static final int ALIAS_MAX_LENGTH = 160;
    public static final int UNIT_MAX_LENGTH = 20;
    static final String AUDIT_RESOURCE_TYPE = "metric_alias";

    private final MetricDefinitionMapper metricDefinitionMapper;
    private final AuditService auditService;

    public MetricDictionaryAdminService(MetricDefinitionMapper metricDefinitionMapper, AuditService auditService) {
        this.metricDefinitionMapper = metricDefinitionMapper;
        this.auditService = auditService;
    }

    /** 列出所有标准指标。 */
    public List<MetricDictionaryAdminController.MetricDefinitionView> listAll() {
        return metricDefinitionMapper.findAll().stream()
                .map(MetricDictionaryAdminController.MetricDefinitionView::from)
                .toList();
    }

    /** 查看单个指标详情，包含别名；指标不存在 → 404。 */
    public MetricDictionaryAdminController.MetricDefinitionDetailView getDetail(String code) {
        MetricDefinition def = requireDefinition(code);
        List<MetricDictionaryAdminController.AliasView> aliasViews = metricDefinitionMapper.findAliasesByCode(code).stream()
                .map(MetricDictionaryAdminService::toView)
                .toList();
        return new MetricDictionaryAdminController.MetricDefinitionDetailView(
                def.getCode(),
                def.getDictionaryId(),
                def.getNationalCode(),
                def.getStandardName(),
                def.getStandardUnit(),
                def.getReportType(),
                def.getComparabilityNote(),
                def.getSortOrder(),
                aliasViews);
    }

    /**
     * 新增别名。指标不存在 → 404；别名为空或超长 → 400；
     * 规范化后与任何指标（含本指标）已有别名相同 → 409。
     */
    @Transactional
    public MetricDictionaryAdminController.AliasView addAlias(long adminAccountId, String code,
                                                              String alias, String requiredUnit) {
        MetricDefinition def = requireDefinition(code);
        String display = alias == null ? "" : alias.strip();
        String normalized = normalizeAlias(display);
        if (normalized.isEmpty()) {
            throw new ApiException(ErrorCode.VALIDATION_FAILED, "别名不能为空");
        }
        if (display.codePointCount(0, display.length()) > ALIAS_MAX_LENGTH) {
            throw new ApiException(ErrorCode.VALIDATION_FAILED, "别名不能超过 " + ALIAS_MAX_LENGTH + " 个字符");
        }
        String unit = normalizeUnit(requiredUnit);
        if (unit != null && unit.codePointCount(0, unit.length()) > UNIT_MAX_LENGTH) {
            throw new ApiException(ErrorCode.VALIDATION_FAILED, "单位不能超过 " + UNIT_MAX_LENGTH + " 个字符");
        }
        MetricAlias existing = metricDefinitionMapper.findAliasByNormalized(normalized);
        if (existing != null) {
            throw conflict(existing, def);
        }

        MetricAlias row = new MetricAlias();
        row.setMetricDefinitionId(def.getId());
        row.setAlias(display);
        row.setAliasNormalized(normalized);
        row.setRequiredUnit(unit);
        try {
            metricDefinitionMapper.insertAlias(row);
        } catch (DuplicateKeyException ex) {
            // 并发新增同一别名
            throw new ApiException(ErrorCode.OPERATION_NOT_ALLOWED, "该别名已存在");
        }
        auditService.success(adminAccountId, AuditAction.ADMIN_METRIC_DICT_UPDATE,
                AuditService.token(AUDIT_RESOURCE_TYPE, row.getId()));
        return toView(row);
    }

    /** 删除别名。指标不存在或别名不属于该指标 → 404。 */
    @Transactional
    public void deleteAlias(long adminAccountId, String code, long aliasId) {
        MetricDefinition def = requireDefinition(code);
        if (metricDefinitionMapper.deleteAlias(def.getId(), aliasId) != 1) {
            throw new ApiException(ErrorCode.RESOURCE_NOT_FOUND, "别名不存在");
        }
        auditService.success(adminAccountId, AuditAction.ADMIN_METRIC_DICT_UPDATE,
                AuditService.token(AUDIT_RESOURCE_TYPE, aliasId));
    }

    /** 与 ObservationMapper.assignMetricDefinitions 的 SQL 规范化保持一致。 */
    public static String normalizeAlias(String raw) {
        if (raw == null) {
            return "";
        }
        return raw.strip()
                .replace(" ", "")
                .replace("\u3000", "")
                .replace('％', '%')
                .toUpperCase(Locale.ROOT);
    }

    /** 单位：去空格、全角％转半角；空白视为不限单位（null）。 */
    static String normalizeUnit(String raw) {
        if (raw == null) {
            return null;
        }
        String unit = raw.strip().replace(" ", "").replace("\u3000", "").replace('％', '%');
        return unit.isEmpty() ? null : unit;
    }

    private MetricDefinition requireDefinition(String code) {
        MetricDefinition def = code == null ? null : metricDefinitionMapper.findByCode(code);
        if (def == null) {
            throw new ApiException(ErrorCode.RESOURCE_NOT_FOUND, "指标不存在");
        }
        return def;
    }

    private ApiException conflict(MetricAlias existing, MetricDefinition target) {
        if (existing.getMetricDefinitionId() != null && existing.getMetricDefinitionId().equals(target.getId())) {
            return new ApiException(ErrorCode.OPERATION_NOT_ALLOWED, "该指标已有此别名");
        }
        return new ApiException(ErrorCode.OPERATION_NOT_ALLOWED, "该别名已被其他指标使用");
    }

    private static MetricDictionaryAdminController.AliasView toView(MetricAlias a) {
        return new MetricDictionaryAdminController.AliasView(a.getId(), a.getAlias(), a.getRequiredUnit());
    }
}
