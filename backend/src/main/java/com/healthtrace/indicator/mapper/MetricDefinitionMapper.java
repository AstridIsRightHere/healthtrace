package com.healthtrace.indicator.mapper;

import com.healthtrace.indicator.domain.MetricAlias;
import com.healthtrace.indicator.domain.MetricDefinition;
import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

import java.util.List;

/**
 * 指标字典访问（FR-018 管理员）。SQL 见 resources/mapper/indicator/MetricDefinitionMapper.xml。
 */
@Mapper
public interface MetricDefinitionMapper {

    List<MetricDefinition> findAll();

    MetricDefinition findByCode(@Param("code") String code);

    List<MetricAlias> findAliasesByCode(@Param("code") String code);

    /** 按规范化别名精确查找（全表唯一，uk_metric_alias_normalized）。 */
    MetricAlias findAliasByNormalized(@Param("aliasNormalized") String aliasNormalized);

    /** 插入别名并回填自增 ID；规范化别名重复时抛 DuplicateKeyException。 */
    int insertAlias(MetricAlias alias);

    /** 删除属于指定指标的别名，返回受影响行数（0 = 不存在或不属于该指标）。 */
    int deleteAlias(@Param("metricDefinitionId") long metricDefinitionId, @Param("aliasId") long aliasId);
}
