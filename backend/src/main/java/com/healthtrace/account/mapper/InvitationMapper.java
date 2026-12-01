package com.healthtrace.account.mapper;

import com.healthtrace.account.domain.Invitation;
import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

import java.time.LocalDateTime;
import java.util.List;

/**
 * INVITATION 表访问。SQL 见 resources/mapper/account/InvitationMapper.xml。
 * 注册时检索与消耗邀请码；管理员（FR-018）生成、查看与禁用邀请码。
 */
@Mapper
public interface InvitationMapper {

    Invitation findByTokenDigest(@Param("tokenDigest") String tokenDigest);

    Invitation findById(@Param("id") long id);

    /**
     * 条件更新消耗邀请码：仅当未使用且未过期时成功，返回 1；并发重复使用时返回 0。
     */
    int markUsed(@Param("id") long id,
                 @Param("usedBy") long usedBy,
                 @Param("now") LocalDateTime now);

    /** 插入新邀请码并回填自增 ID（管理员生成，FR-018）。 */
    int insert(Invitation invitation);

    /** 列出所有邀请码，新的在前（管理员查看，FR-018）。 */
    List<Invitation> findAll();

    /**
     * 禁用邀请码：仅当未使用时把过期时间提前到 now（已过期的保持原过期时间）。
     * 返回 0 表示邀请码不存在或已被使用，调用方需区分。
     */
    int disable(@Param("id") long id, @Param("now") LocalDateTime now);
}
