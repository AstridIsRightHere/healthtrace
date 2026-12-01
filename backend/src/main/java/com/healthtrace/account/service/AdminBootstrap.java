package com.healthtrace.account.service;

import com.healthtrace.account.domain.Account;
import com.healthtrace.account.domain.AccountRole;
import com.healthtrace.account.domain.AccountStatus;
import com.healthtrace.account.mapper.AccountMapper;
import com.healthtrace.common.security.EmailProtector;
import com.healthtrace.rights.audit.AuditAction;
import com.healthtrace.rights.audit.AuditService;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.context.event.ApplicationReadyEvent;
import org.springframework.context.event.EventListener;
import org.springframework.stereotype.Component;
import org.springframework.transaction.annotation.Transactional;

import java.time.Clock;
import java.time.LocalDateTime;

/**
 * 引导管理员（FR-018）：系统没有“注册管理员”的入口，首个管理员由运维通过环境变量
 * HT_BOOTSTRAP_ADMIN_EMAIL 指定。启动时若该邮箱对应账号存在、邮箱已验证且状态为 ACTIVE，则提升为 ADMIN。
 * <p>幂等：已是 ADMIN 时不写库、不写审计。日志不输出邮箱明文，只输出账号 ID。</p>
 */
@Component
public class AdminBootstrap {

    private static final Logger log = LoggerFactory.getLogger(AdminBootstrap.class);

    private final AccountMapper accountMapper;
    private final EmailProtector emailProtector;
    private final AuditService auditService;
    private final Clock clock;
    private final String bootstrapEmail;

    public AdminBootstrap(AccountMapper accountMapper,
                          EmailProtector emailProtector,
                          AuditService auditService,
                          Clock clock,
                          @Value("${healthtrace.admin.bootstrap-email:}") String bootstrapEmail) {
        this.accountMapper = accountMapper;
        this.emailProtector = emailProtector;
        this.auditService = auditService;
        this.clock = clock;
        this.bootstrapEmail = bootstrapEmail;
    }

    @EventListener(ApplicationReadyEvent.class)
    public void onApplicationReady() {
        promoteConfiguredAdmin();
    }

    /** 结果：NOT_CONFIGURED / ACCOUNT_NOT_FOUND / NOT_VERIFIED / ALREADY_ADMIN / PROMOTED。 */
    public enum Result { NOT_CONFIGURED, ACCOUNT_NOT_FOUND, NOT_VERIFIED, ALREADY_ADMIN, PROMOTED }

    @Transactional
    public Result promoteConfiguredAdmin() {
        if (bootstrapEmail == null || bootstrapEmail.isBlank()) {
            return Result.NOT_CONFIGURED;
        }
        Account account = accountMapper.findByEmailIndex(emailProtector.index(bootstrapEmail.strip()));
        if (account == null) {
            log.warn("引导管理员：HT_BOOTSTRAP_ADMIN_EMAIL 对应的账号不存在，跳过（请先用邀请码注册并验证邮箱）");
            return Result.ACCOUNT_NOT_FOUND;
        }
        if (account.getEmailVerifiedAt() == null || account.getStatus() != AccountStatus.ACTIVE) {
            log.warn("引导管理员：账号 id={} 邮箱未验证或状态不是 ACTIVE，跳过", account.getId());
            return Result.NOT_VERIFIED;
        }
        if (account.getRole() == AccountRole.ADMIN) {
            return Result.ALREADY_ADMIN;
        }
        LocalDateTime now = LocalDateTime.now(clock);
        if (accountMapper.updateRole(account.getId(), AccountRole.ADMIN, now) != 1) {
            return Result.ALREADY_ADMIN;
        }
        auditService.success(null, AuditAction.ADMIN_BOOTSTRAP_PROMOTE, AuditService.token("account", account.getId()));
        log.info("引导管理员：账号 id={} 已提升为 ADMIN", account.getId());
        return Result.PROMOTED;
    }
}
