package com.healthtrace.integration;

import com.healthtrace.account.api.admin.InvitationAdminController;
import com.healthtrace.account.api.admin.MetricDictionaryAdminController;
import com.healthtrace.account.domain.AccountPrincipal;
import com.healthtrace.account.domain.AccountRole;
import com.healthtrace.account.mapper.AccountMapper;
import com.healthtrace.account.service.AccountMailSender;
import com.healthtrace.account.service.AccountService;
import com.healthtrace.account.service.AccountView;
import com.healthtrace.account.service.AdminBootstrap;
import com.healthtrace.account.service.InvitationAdminService;
import com.healthtrace.common.security.EmailProtector;
import com.healthtrace.common.web.ApiException;
import com.healthtrace.common.web.ErrorCode;
import com.healthtrace.indicator.service.MetricDictionaryAdminService;
import com.healthtrace.rights.audit.AuditService;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.mockito.ArgumentCaptor;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.testcontainers.service.connection.ServiceConnection;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.support.GeneratedKeyHolder;
import org.springframework.jdbc.support.KeyHolder;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.testcontainers.junit.jupiter.Container;
import org.testcontainers.junit.jupiter.Testcontainers;
import org.testcontainers.mysql.MySQLContainer;

import java.nio.file.Path;
import java.sql.PreparedStatement;
import java.sql.Statement;
import java.time.Clock;
import java.time.LocalDateTime;
import java.util.HexFormat;
import java.util.UUID;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.verify;

/**
 * FR-018 管理员的真实 MySQL 验证（V14 role 列 NOT NULL）：
 * 管理员生成邀请码 → 新用户用明文注册成功且角色为 USER → 验证邮箱后可登录；
 * 已使用的邀请码不能禁用；别名唯一约束；引导管理员幂等。需要 Docker，CI 随 mvn verify 执行。
 */
@SpringBootTest(properties = "SPRING_PROFILES_ACTIVE=test")
@Testcontainers
class AdminIntegrationTest {

    @Container
    @ServiceConnection
    static final MySQLContainer MYSQL = new MySQLContainer("mysql:8.4");

    @TempDir
    static Path storageRoot;

    @DynamicPropertySource
    static void properties(DynamicPropertyRegistry registry) {
        registry.add("healthtrace.security.email-encryption-key",
                () -> "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=");
        registry.add("healthtrace.security.email-index-key",
                () -> "ZmVkY2JhOTg3NjU0MzIxMGZlZGNiYTk4NzY1NDMyMTA=");
        registry.add("healthtrace.storage.local.root", () -> storageRoot.toString());
        registry.add("healthtrace.storage.encryption-key", () -> "c3RvcmFnZS1maWxlLWtleS0wMTIzNDU2Nzg5YWJjZGU=");
        registry.add("healthtrace.ocr.encryption-key", () -> "YWJjZGVmMDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODk=");
        registry.add("healthtrace.ocr.baidu.api-key", () -> "test-api-key");
        registry.add("healthtrace.ocr.baidu.secret-key", () -> "test-secret-key");
        registry.add("healthtrace.deletion.purge-retry-enabled", () -> "false");
    }

    private static final LocalDateTime NOW = LocalDateTime.of(2026, 3, 1, 8, 0);
    private static final String PASSWORD = "correct horse battery";

    @MockitoBean
    private AccountMailSender accountMailSender;

    @Autowired
    private JdbcTemplate jdbc;
    @Autowired
    private AccountService accountService;
    @Autowired
    private InvitationAdminService invitationAdminService;
    @Autowired
    private MetricDictionaryAdminService dictionaryService;
    @Autowired
    private AccountMapper accountMapper;
    @Autowired
    private EmailProtector emailProtector;
    @Autowired
    private AuditService auditService;
    @Autowired
    private Clock clock;

    @Test
    void adminInvitationLetsNewUserRegisterAsUserAndLogin() {
        long adminId = seedAdmin();
        InvitationAdminController.InvitationCreatedView invitation = invitationAdminService.createInvitation(adminId, 7);

        String email = UUID.randomUUID() + "@example.test";
        AccountView registered = accountService.register(invitation.plainToken(), email, PASSWORD);

        assertThat(registered.role()).isEqualTo(AccountRole.USER);
        assertThat(jdbc.queryForObject("SELECT role FROM account WHERE id = ?", String.class, registered.id()))
                .isEqualTo("USER");
        assertThat(count("SELECT COUNT(*) FROM invitation WHERE id = ? AND used_by = ?", invitation.id(), registered.id()))
                .isEqualTo(1);
        assertThat(count("SELECT COUNT(*) FROM audit_event WHERE action = 'ADMIN_INVITATION_CREATE' "
                + "AND actor_account_id = ? AND resource_token = ?", adminId, "invitation:" + invitation.id()))
                .isEqualTo(1);

        ArgumentCaptor<String> token = ArgumentCaptor.forClass(String.class);
        verify(accountMailSender).sendEmailVerification(eq(email), token.capture());
        accountService.confirmEmailVerification(token.getValue());
        AccountPrincipal principal = accountService.authenticate(email, PASSWORD);
        assertThat(principal.accountId()).isEqualTo(registered.id());
        assertThat(principal.role()).isEqualTo(AccountRole.USER);

        // 同一邀请码不能再次使用；已使用的邀请码不能禁用
        assertThatThrownBy(() -> accountService.register(invitation.plainToken(),
                UUID.randomUUID() + "@example.test", PASSWORD)).isInstanceOf(ApiException.class);
        assertThatThrownBy(() -> invitationAdminService.disableInvitation(invitation.id(), adminId))
                .isInstanceOf(ApiException.class)
                .extracting(e -> ((ApiException) e).getErrorCode())
                .isEqualTo(ErrorCode.OPERATION_NOT_ALLOWED);
    }

    @Test
    void disabledInvitationCannotRegisterAndDisableIsAudited() {
        long adminId = seedAdmin();
        InvitationAdminController.InvitationCreatedView invitation = invitationAdminService.createInvitation(adminId, 30);
        invitationAdminService.disableInvitation(invitation.id(), adminId);

        assertThatThrownBy(() -> accountService.register(invitation.plainToken(),
                UUID.randomUUID() + "@example.test", PASSWORD)).isInstanceOf(ApiException.class);
        assertThat(count("SELECT COUNT(*) FROM audit_event WHERE action = 'ADMIN_INVITATION_DISABLE' "
                + "AND resource_token = ?", "invitation:" + invitation.id())).isEqualTo(1);
        assertThatThrownBy(() -> invitationAdminService.disableInvitation(Long.MAX_VALUE, adminId))
                .isInstanceOf(ApiException.class)
                .extracting(e -> ((ApiException) e).getErrorCode())
                .isEqualTo(ErrorCode.RESOURCE_NOT_FOUND);
    }

    @Test
    void aliasConflictsAcrossMetricsAndDeleteWorks() {
        long adminId = seedAdmin();
        // V5 种子：WBC 已是白细胞计数的别名
        assertThatThrownBy(() -> dictionaryService.addAlias(adminId, "RBC", " wbc ", null))
                .isInstanceOf(ApiException.class)
                .extracting(e -> ((ApiException) e).getErrorCode())
                .isEqualTo(ErrorCode.OPERATION_NOT_ALLOWED);

        String alias = "测试别名" + UUID.randomUUID().toString().substring(0, 8);
        MetricDictionaryAdminController.AliasView added = dictionaryService.addAlias(adminId, "WBC", alias, null);
        assertThat(dictionaryService.getDetail("WBC").aliases())
                .extracting(MetricDictionaryAdminController.AliasView::alias).contains(alias);
        assertThatThrownBy(() -> dictionaryService.deleteAlias(adminId, "RBC", added.id()))
                .isInstanceOf(ApiException.class)
                .extracting(e -> ((ApiException) e).getErrorCode())
                .isEqualTo(ErrorCode.RESOURCE_NOT_FOUND);
        dictionaryService.deleteAlias(adminId, "WBC", added.id());
        assertThat(count("SELECT COUNT(*) FROM metric_alias WHERE id = ?", added.id())).isZero();
        assertThat(count("SELECT COUNT(*) FROM audit_event WHERE action = 'ADMIN_METRIC_DICT_UPDATE' "
                + "AND resource_token = ?", "metric_alias:" + added.id())).isEqualTo(2);
    }

    @Test
    void bootstrapPromotesVerifiedAccountIdempotently() {
        long adminId = seedAdmin();
        InvitationAdminController.InvitationCreatedView invitation = invitationAdminService.createInvitation(adminId, 1);
        String email = UUID.randomUUID() + "@example.test";
        AccountView registered = accountService.register(invitation.plainToken(), email, PASSWORD);

        AdminBootstrap bootstrap = new AdminBootstrap(accountMapper, emailProtector, auditService, clock, email);
        assertThat(bootstrap.promoteConfiguredAdmin()).isEqualTo(AdminBootstrap.Result.NOT_VERIFIED);

        ArgumentCaptor<String> token = ArgumentCaptor.forClass(String.class);
        verify(accountMailSender).sendEmailVerification(eq(email), token.capture());
        accountService.confirmEmailVerification(token.getValue());

        assertThat(bootstrap.promoteConfiguredAdmin()).isEqualTo(AdminBootstrap.Result.PROMOTED);
        assertThat(bootstrap.promoteConfiguredAdmin()).isEqualTo(AdminBootstrap.Result.ALREADY_ADMIN);
        assertThat(accountService.authenticate(email, PASSWORD).role()).isEqualTo(AccountRole.ADMIN);
        assertThat(count("SELECT COUNT(*) FROM audit_event WHERE action = 'ADMIN_BOOTSTRAP_PROMOTE' "
                + "AND resource_token = ?", "account:" + registered.id())).isEqualTo(1);
    }

    // ---- 种子数据 ----

    private long seedAdmin() {
        String email = UUID.randomUUID().toString();
        return insert("""
                INSERT INTO account (email_ciphertext, email_index, password_hash, status, role, created_at, updated_at)
                VALUES (?, ?, ?, 'ACTIVE', 'ADMIN', ?, ?)""",
                email.getBytes(), HexFormat.of().formatHex((email + email).getBytes()).substring(0, 64),
                "{noop}x", NOW, NOW);
    }

    private int count(String sql, Object... args) {
        Integer n = jdbc.queryForObject(sql, Integer.class, args);
        return n == null ? 0 : n;
    }

    private long insert(String sql, Object... args) {
        KeyHolder keys = new GeneratedKeyHolder();
        jdbc.update(con -> {
            PreparedStatement ps = con.prepareStatement(sql, Statement.RETURN_GENERATED_KEYS);
            for (int i = 0; i < args.length; i++) {
                ps.setObject(i + 1, args[i]);
            }
            return ps;
        }, keys);
        return keys.getKey().longValue();
    }
}
