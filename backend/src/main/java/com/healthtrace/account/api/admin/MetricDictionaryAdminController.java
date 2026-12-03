package com.healthtrace.account.api.admin;

import com.healthtrace.account.domain.AccountPrincipal;
import com.healthtrace.common.web.ApiException;
import com.healthtrace.common.web.ErrorCode;
import com.healthtrace.indicator.domain.MetricDefinition;
import com.healthtrace.indicator.service.MetricDictionaryAdminService;
import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;
import org.springframework.http.HttpStatus;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.*;

import java.util.List;

/**
 * 管理员：指标字典管理（FR-018）。
 * 查看 18 项标准指标，新增与删除别名；不涉及任何患者数据。
 */
@RestController
@RequestMapping("/api/v1/admin/metric-dictionary")
public class MetricDictionaryAdminController {

    private final MetricDictionaryAdminService metricDictionaryAdminService;

    public MetricDictionaryAdminController(MetricDictionaryAdminService metricDictionaryAdminService) {
        this.metricDictionaryAdminService = metricDictionaryAdminService;
    }

    /**
     * 列出所有标准指标（GET /api/v1/admin/metric-dictionary）。
     */
    @GetMapping
    public List<MetricDefinitionView> listMetricDefinitions() {
        return metricDictionaryAdminService.listAll();
    }

    /**
     * 查看单个指标详情，包含别名（GET /api/v1/admin/metric-dictionary/{code}）。
     */
    @GetMapping("/{code}")
    public MetricDefinitionDetailView getMetricDefinition(@PathVariable String code) {
        return metricDictionaryAdminService.getDetail(code);
    }

    /**
     * 新增别名（POST /api/v1/admin/metric-dictionary/{code}/aliases）。
     * 与任何指标已有别名冲突 → 409；指标不存在 → 404。
     */
    @PostMapping("/{code}/aliases")
    @ResponseStatus(HttpStatus.CREATED)
    public AliasView addAlias(@PathVariable String code,
                              @Valid @RequestBody AddAliasRequest request,
                              @AuthenticationPrincipal AccountPrincipal principal) {
        if (principal == null) {
            throw new ApiException(ErrorCode.UNAUTHENTICATED);
        }
        return metricDictionaryAdminService.addAlias(principal.accountId(), code, request.alias(), request.requiredUnit());
    }

    /** 删除别名（DELETE /api/v1/admin/metric-dictionary/{code}/aliases/{aliasId}）。 */
    @DeleteMapping("/{code}/aliases/{aliasId}")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    public void deleteAlias(@PathVariable String code,
                            @PathVariable long aliasId,
                            @AuthenticationPrincipal AccountPrincipal principal) {
        if (principal == null) {
            throw new ApiException(ErrorCode.UNAUTHENTICATED);
        }
        metricDictionaryAdminService.deleteAlias(principal.accountId(), code, aliasId);
    }

    public record AddAliasRequest(
            @NotBlank @Size(max = MetricDictionaryAdminService.ALIAS_MAX_LENGTH) String alias,
            @Size(max = MetricDictionaryAdminService.UNIT_MAX_LENGTH) String requiredUnit
    ) {
    }

    public record MetricDefinitionView(
            String code,
            String dictionaryId,
            String nationalCode,
            String standardName,
            String standardUnit,
            String reportType,
            String comparabilityNote,
            int sortOrder
    ) {
        public static MetricDefinitionView from(MetricDefinition def) {
            return new MetricDefinitionView(
                    def.getCode(),
                    def.getDictionaryId(),
                    def.getNationalCode(),
                    def.getStandardName(),
                    def.getStandardUnit(),
                    def.getReportType(),
                    def.getComparabilityNote(),
                    def.getSortOrder()
            );
        }
    }

    public record MetricDefinitionDetailView(
            String code,
            String dictionaryId,
            String nationalCode,
            String standardName,
            String standardUnit,
            String reportType,
            String comparabilityNote,
            int sortOrder,
            List<AliasView> aliases
    ) {
    }

    public record AliasView(
            long id,
            String alias,
            String requiredUnit
    ) {
    }
}
