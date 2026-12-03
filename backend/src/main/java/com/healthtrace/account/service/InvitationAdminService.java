package com.healthtrace.account.service;

import com.healthtrace.account.api.admin.InvitationAdminController;
import com.healthtrace.account.domain.Invitation;
import com.healthtrace.account.mapper.InvitationMapper;
import com.healthtrace.common.security.OpaqueTokens;
import com.healthtrace.common.web.ApiException;
import com.healthtrace.common.web.ErrorCode;
import com.healthtrace.rights.audit.AuditAction;
import com.healthtrace.rights.audit.AuditService;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.time.Clock;
import java.time.LocalDateTime;
import java.time.temporal.ChronoUnit;
import java.util.List;

/**
 * 管理员：邀请码生成、禁用与查询（FR-018）。
 * <p>明文邀请码只在生成时返回一次；数据库只保存 {@link OpaqueTokens#digest(String)} 摘要，
 * 与注册时 {@code AccountService.register} 的校验方式一致。</p>
 */
@Service
public class InvitationAdminService {

    /** 邀请码有效天数范围，与 CreateInvitationRequest 的 @Min/@Max 一致。 */
    public static final int MIN_VALID_DAYS = 1;
    public static final int MAX_VALID_DAYS = 365;

    static final String AUDIT_RESOURCE_TYPE = "invitation";

    private final InvitationMapper invitationMapper;
    private final AuditService auditService;
    private final Clock clock;

    public InvitationAdminService(InvitationMapper invitationMapper,
                                  AuditService auditService,
                                  Clock clock) {
        this.invitationMapper = invitationMapper;
        this.auditService = auditService;
        this.clock = clock;
    }

    /** 生成邀请码。validDays 须在 1～365 之间（控制器已校验，这里再兜底）。 */
    @Transactional
    public InvitationAdminController.InvitationCreatedView createInvitation(long adminAccountId, int validDays) {
        if (validDays < MIN_VALID_DAYS || validDays > MAX_VALID_DAYS) {
            throw new ApiException(ErrorCode.VALIDATION_FAILED, "有效天数须在 1～365 之间");
        }
        LocalDateTime now = LocalDateTime.now(clock);
        String plainToken = OpaqueTokens.generate();
        LocalDateTime expiresAt = now.plusDays(validDays);

        Invitation invitation = new Invitation();
        invitation.setIssuerAccountId(adminAccountId);
        invitation.setTokenDigest(OpaqueTokens.digest(plainToken));
        invitation.setExpiresAt(expiresAt);
        invitationMapper.insert(invitation);

        auditService.success(adminAccountId, AuditAction.ADMIN_INVITATION_CREATE,
                AuditService.token(AUDIT_RESOURCE_TYPE, invitation.getId()));
        return new InvitationAdminController.InvitationCreatedView(invitation.getId(), plainToken, expiresAt);
    }

    /** 列出所有邀请码（不含明文与摘要）。 */
    public List<InvitationAdminController.InvitationListItemView> listAll() {
        return invitationMapper.findAll().stream()
                .map(inv -> new InvitationAdminController.InvitationListItemView(
                        inv.getId(),
                        inv.getCreatedAt(),
                        inv.getExpiresAt(),
                        inv.getUsedAt() != null,
                        inv.getUsedAt(),
                        inv.getUsedBy()))
                .toList();
    }

    /**
     * 禁用邀请码：不存在 → 404；已被使用 → 409；未使用的（含已过期）把过期时间提前到当前时刻，可重复调用。
     */
    @Transactional
    public void disableInvitation(long invitationId, long adminAccountId) {
        Invitation invitation = invitationMapper.findById(invitationId);
        if (invitation == null) {
            throw new ApiException(ErrorCode.RESOURCE_NOT_FOUND, "邀请码不存在");
        }
        if (invitation.getUsedAt() != null) {
            throw new ApiException(ErrorCode.OPERATION_NOT_ALLOWED, "邀请码已被使用，无法禁用");
        }
        LocalDateTime now = LocalDateTime.now(clock);
        // invitation.expires_at 是 DATETIME（无小数秒），MySQL 会四舍五入：直接写带纳秒的“现在”
        // 可能被进位到未来 1 秒，使刚禁用的邀请码仍可注册。截断到秒后再写。
        if (invitationMapper.disable(invitationId, now.truncatedTo(ChronoUnit.SECONDS)) != 1) {
            // 查询与更新之间被注册消耗
            throw new ApiException(ErrorCode.OPERATION_NOT_ALLOWED, "邀请码已被使用，无法禁用");
        }
        auditService.success(adminAccountId, AuditAction.ADMIN_INVITATION_DISABLE,
                AuditService.token(AUDIT_RESOURCE_TYPE, invitationId));
    }
}
