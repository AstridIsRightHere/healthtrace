package com.healthtrace.account.service;

import com.healthtrace.account.api.admin.InvitationAdminController;
import com.healthtrace.account.api.admin.MetricDictionaryAdminController;
import com.healthtrace.account.domain.Account;
import com.healthtrace.account.domain.AccountRole;
import com.healthtrace.account.domain.AccountStatus;
import com.healthtrace.account.domain.Invitation;
import com.healthtrace.account.mapper.AccountMapper;
import com.healthtrace.account.mapper.InvitationMapper;
import com.healthtrace.common.security.EmailProtector;
import com.healthtrace.common.security.OpaqueTokens;
import com.healthtrace.common.web.ApiException;
import com.healthtrace.common.web.ErrorCode;
import com.healthtrace.indicator.domain.MetricAlias;
import com.healthtrace.indicator.domain.MetricDefinition;
import com.healthtrace.indicator.mapper.MetricDefinitionMapper;
import com.healthtrace.indicator.service.MetricDictionaryAdminService;
import com.healthtrace.rights.audit.AuditAction;
import com.healthtrace.rights.audit.AuditService;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Nested;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import org.mockito.ArgumentCaptor;
import org.springframework.dao.DuplicateKeyException;

import java.time.Clock;
import java.time.Instant;
import java.time.LocalDateTime;
import java.time.ZoneOffset;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;

/**
 * FR-018 管理员服务单元测试：邀请码生成/禁用、字典别名维护、引导管理员。不连数据库。
 */
class AdminServiceTest {

    private static final Instant NOW_INSTANT = Instant.parse("2026-11-27T02:00:00Z");
    private static final LocalDateTime NOW = LocalDateTime.ofInstant(NOW_INSTANT, ZoneOffset.UTC);
    private static final Clock CLOCK = Clock.fixed(NOW_INSTANT, ZoneOffset.UTC);
    private static final long ADMIN_ID = 1L;

    private AuditService auditService;

    @BeforeEach
    void setUpAudit() {
        auditService = mock(AuditService.class);
    }

    @Nested
    class Invitations {

        private InvitationMapper invitationMapper;
        private InvitationAdminService service;

        @BeforeEach
        void setUp() {
            invitationMapper = mock(InvitationMapper.class);
            service = new InvitationAdminService(invitationMapper, auditService, CLOCK);
        }

        private Invitation stored(long id, LocalDateTime usedAt) {
            Invitation inv = new Invitation();
            inv.setId(id);
            inv.setExpiresAt(NOW.plusDays(3));
            inv.setUsedAt(usedAt);
            return inv;
        }

        @Test
        void createStoresDigestOnlyAndAuditsInvitationId() {
            when(invitationMapper.insert(any())).thenAnswer(call -> {
                call.<Invitation>getArgument(0).setId(5L);
                return 1;
            });

            InvitationAdminController.InvitationCreatedView view = service.createInvitation(ADMIN_ID, 7);

            ArgumentCaptor<Invitation> saved = ArgumentCaptor.forClass(Invitation.class);
            verify(invitationMapper).insert(saved.capture());
            // 摘要与注册校验同一算法：注册时 findByTokenDigest(OpaqueTokens.digest(code)) 能找到
            assertThat(saved.getValue().getTokenDigest()).isEqualTo(OpaqueTokens.digest(view.plainToken()));
            assertThat(saved.getValue().getTokenDigest()).isNotEqualTo(view.plainToken());
            assertThat(saved.getValue().getIssuerAccountId()).isEqualTo(ADMIN_ID);
            assertThat(saved.getValue().getExpiresAt()).isEqualTo(NOW.plusDays(7));
            assertThat(view.id()).isEqualTo(5L);
            assertThat(view.plainToken()).hasSize(43);
            verify(auditService).success(ADMIN_ID, AuditAction.ADMIN_INVITATION_CREATE, "invitation:5");
        }

        @Test
        void eachInvitationGetsDistinctToken() {
            when(invitationMapper.insert(any())).thenAnswer(call -> {
                call.<Invitation>getArgument(0).setId(6L);
                return 1;
            });
            String a = service.createInvitation(ADMIN_ID, 1).plainToken();
            String b = service.createInvitation(ADMIN_ID, 1).plainToken();
            assertThat(a).isNotEqualTo(b);
        }

        @ParameterizedTest
        @ValueSource(ints = {0, -1, 366})
        void outOfRangeValidDaysRejected(int days) {
            assertThatThrownBy(() -> service.createInvitation(ADMIN_ID, days))
                    .isInstanceOf(ApiException.class)
                    .extracting(e -> ((ApiException) e).getErrorCode())
                    .isEqualTo(ErrorCode.VALIDATION_FAILED);
            verifyNoInteractions(invitationMapper, auditService);
        }

        @Test
        void disableMissingIs404() {
            when(invitationMapper.findById(99L)).thenReturn(null);
            assertThatThrownBy(() -> service.disableInvitation(99L, ADMIN_ID))
                    .isInstanceOf(ApiException.class)
                    .extracting(e -> ((ApiException) e).getErrorCode())
                    .isEqualTo(ErrorCode.RESOURCE_NOT_FOUND);
            verify(invitationMapper, never()).disable(anyLong(), any());
            verifyNoInteractions(auditService);
        }

        @Test
        void disableUsedIs409() {
            when(invitationMapper.findById(5L)).thenReturn(stored(5L, NOW.minusDays(1)));
            assertThatThrownBy(() -> service.disableInvitation(5L, ADMIN_ID))
                    .isInstanceOf(ApiException.class)
                    .extracting(e -> ((ApiException) e).getErrorCode())
                    .isEqualTo(ErrorCode.OPERATION_NOT_ALLOWED);
            verify(invitationMapper, never()).disable(anyLong(), any());
            verifyNoInteractions(auditService);
        }

        @Test
        void disableRacingWithRegistrationIs409() {
            when(invitationMapper.findById(5L)).thenReturn(stored(5L, null));
            when(invitationMapper.disable(5L, NOW)).thenReturn(0);
            assertThatThrownBy(() -> service.disableInvitation(5L, ADMIN_ID))
                    .isInstanceOf(ApiException.class)
                    .extracting(e -> ((ApiException) e).getErrorCode())
                    .isEqualTo(ErrorCode.OPERATION_NOT_ALLOWED);
            verifyNoInteractions(auditService);
        }

        @Test
        void disableUnusedAuditsTargetId() {
            when(invitationMapper.findById(5L)).thenReturn(stored(5L, null));
            when(invitationMapper.disable(5L, NOW)).thenReturn(1);
            service.disableInvitation(5L, ADMIN_ID);
            verify(auditService).success(ADMIN_ID, AuditAction.ADMIN_INVITATION_DISABLE, "invitation:5");
        }
    }

    @Nested
    class Dictionary {

        private MetricDefinitionMapper mapper;
        private MetricDictionaryAdminService service;

        @BeforeEach
        void setUp() {
            mapper = mock(MetricDefinitionMapper.class);
            service = new MetricDictionaryAdminService(mapper, auditService);
            when(mapper.findByCode("WBC")).thenReturn(definition(1L, "WBC"));
            when(mapper.findByCode("RBC")).thenReturn(definition(2L, "RBC"));
        }

        private MetricDefinition definition(long id, String code) {
            MetricDefinition d = new MetricDefinition();
            d.setId(id);
            d.setCode(code);
            return d;
        }

        private MetricAlias existing(long id, long definitionId) {
            MetricAlias a = new MetricAlias();
            a.setId(id);
            a.setMetricDefinitionId(definitionId);
            return a;
        }

        @Test
        void normalizationMatchesObservationMatchingRule() {
            assertThat(MetricDictionaryAdminService.normalizeAlias("  白 细　胞 wbc ")).isEqualTo("白细胞WBC");
            assertThat(MetricDictionaryAdminService.normalizeAlias("neut％")).isEqualTo("NEUT%");
        }

        @Test
        void addAliasStoresNormalizedAndAudits() {
            when(mapper.insertAlias(any())).thenAnswer(call -> {
                call.<MetricAlias>getArgument(0).setId(80L);
                return 1;
            });

            MetricDictionaryAdminController.AliasView view = service.addAlias(ADMIN_ID, "WBC", " 白血球 ", " ");

            ArgumentCaptor<MetricAlias> saved = ArgumentCaptor.forClass(MetricAlias.class);
            verify(mapper).insertAlias(saved.capture());
            assertThat(saved.getValue().getMetricDefinitionId()).isEqualTo(1L);
            assertThat(saved.getValue().getAlias()).isEqualTo("白血球");
            assertThat(saved.getValue().getAliasNormalized()).isEqualTo("白血球");
            assertThat(saved.getValue().getRequiredUnit()).isNull();
            assertThat(view.id()).isEqualTo(80L);
            verify(auditService).success(ADMIN_ID, AuditAction.ADMIN_METRIC_DICT_UPDATE, "metric_alias:80");
        }

        @Test
        void aliasUsedByAnotherMetricIs409() {
            when(mapper.findAliasByNormalized("WBC")).thenReturn(existing(3L, 1L));
            assertThatThrownBy(() -> service.addAlias(ADMIN_ID, "RBC", "wbc", null))
                    .isInstanceOf(ApiException.class)
                    .hasMessageContaining("其他指标")
                    .extracting(e -> ((ApiException) e).getErrorCode())
                    .isEqualTo(ErrorCode.OPERATION_NOT_ALLOWED);
            verify(mapper, never()).insertAlias(any());
            verifyNoInteractions(auditService);
        }

        @Test
        void duplicateKeyRaceIs409() {
            when(mapper.insertAlias(any())).thenThrow(new DuplicateKeyException("uk_metric_alias_normalized"));
            assertThatThrownBy(() -> service.addAlias(ADMIN_ID, "WBC", "白血球", null))
                    .isInstanceOf(ApiException.class)
                    .extracting(e -> ((ApiException) e).getErrorCode())
                    .isEqualTo(ErrorCode.OPERATION_NOT_ALLOWED);
            verifyNoInteractions(auditService);
        }

        @Test
        void unknownMetricIs404() {
            assertThatThrownBy(() -> service.addAlias(ADMIN_ID, "NOPE", "x", null))
                    .isInstanceOf(ApiException.class)
                    .extracting(e -> ((ApiException) e).getErrorCode())
                    .isEqualTo(ErrorCode.RESOURCE_NOT_FOUND);
        }

        @Test
        void blankAfterNormalizationIs400() {
            assertThatThrownBy(() -> service.addAlias(ADMIN_ID, "WBC", " 　 ", null))
                    .isInstanceOf(ApiException.class)
                    .extracting(e -> ((ApiException) e).getErrorCode())
                    .isEqualTo(ErrorCode.VALIDATION_FAILED);
        }

        @Test
        void deleteAliasOfOtherMetricIs404() {
            when(mapper.deleteAlias(1L, 50L)).thenReturn(0);
            assertThatThrownBy(() -> service.deleteAlias(ADMIN_ID, "WBC", 50L))
                    .isInstanceOf(ApiException.class)
                    .extracting(e -> ((ApiException) e).getErrorCode())
                    .isEqualTo(ErrorCode.RESOURCE_NOT_FOUND);
            verifyNoInteractions(auditService);
        }

        @Test
        void deleteAliasAudits() {
            when(mapper.deleteAlias(1L, 50L)).thenReturn(1);
            service.deleteAlias(ADMIN_ID, "WBC", 50L);
            verify(auditService).success(ADMIN_ID, AuditAction.ADMIN_METRIC_DICT_UPDATE, "metric_alias:50");
        }
    }

    @Nested
    class Bootstrap {

        private static final String EMAIL = "bootstrap.admin@example.test";
        private AccountMapper accountMapper;
        private EmailProtector emailProtector;

        @BeforeEach
        void setUp() {
            accountMapper = mock(AccountMapper.class);
            emailProtector = new EmailProtector(AccountServiceTest.testKeys());
        }

        private AdminBootstrap bootstrap(String email) {
            return new AdminBootstrap(accountMapper, emailProtector, auditService, CLOCK, email);
        }

        private Account account(AccountRole role, boolean verified, AccountStatus status) {
            Account a = new Account();
            a.setId(9L);
            a.setRole(role);
            a.setStatus(status);
            a.setEmailVerifiedAt(verified ? NOW.minusDays(1) : null);
            return a;
        }

        @Test
        void notConfiguredDoesNothing() {
            assertThat(bootstrap("").promoteConfiguredAdmin()).isEqualTo(AdminBootstrap.Result.NOT_CONFIGURED);
            verifyNoInteractions(accountMapper, auditService);
        }

        @Test
        void missingAccountSkipped() {
            assertThat(bootstrap(EMAIL).promoteConfiguredAdmin()).isEqualTo(AdminBootstrap.Result.ACCOUNT_NOT_FOUND);
            verify(accountMapper, never()).updateRole(anyLong(), any(), any());
            verifyNoInteractions(auditService);
        }

        @Test
        void unverifiedAccountNotPromoted() {
            when(accountMapper.findByEmailIndex(emailProtector.index(EMAIL)))
                    .thenReturn(account(AccountRole.USER, false, AccountStatus.UNVERIFIED));
            assertThat(bootstrap(EMAIL).promoteConfiguredAdmin()).isEqualTo(AdminBootstrap.Result.NOT_VERIFIED);
            verify(accountMapper, never()).updateRole(anyLong(), any(), any());
        }

        @Test
        void verifiedUserPromotedOnceAndAudited() {
            when(accountMapper.findByEmailIndex(emailProtector.index(EMAIL)))
                    .thenReturn(account(AccountRole.USER, true, AccountStatus.ACTIVE));
            when(accountMapper.updateRole(9L, AccountRole.ADMIN, NOW)).thenReturn(1);
            // 邮箱大小写与首尾空格不影响匹配
            assertThat(bootstrap("  Bootstrap.Admin@Example.TEST ").promoteConfiguredAdmin())
                    .isEqualTo(AdminBootstrap.Result.PROMOTED);
            verify(auditService).success(null, AuditAction.ADMIN_BOOTSTRAP_PROMOTE, "account:9");
        }

        @Test
        void alreadyAdminIsIdempotent() {
            when(accountMapper.findByEmailIndex(emailProtector.index(EMAIL)))
                    .thenReturn(account(AccountRole.ADMIN, true, AccountStatus.ACTIVE));
            assertThat(bootstrap(EMAIL).promoteConfiguredAdmin()).isEqualTo(AdminBootstrap.Result.ALREADY_ADMIN);
            verify(accountMapper, never()).updateRole(anyLong(), any(), any());
            verify(auditService, never()).success(any(), any(), anyString());
        }
    }
}
