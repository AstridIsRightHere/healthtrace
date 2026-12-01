package com.healthtrace.account.api.admin;

import com.healthtrace.account.api.AccountController;
import com.healthtrace.account.api.CsrfController;
import com.healthtrace.account.domain.AccountPrincipal;
import com.healthtrace.account.domain.AccountRole;
import com.healthtrace.account.domain.AccountStatus;
import com.healthtrace.account.service.AccountService;
import com.healthtrace.account.service.AccountView;
import com.healthtrace.account.service.InvitationAdminService;
import com.healthtrace.common.ClockConfig;
import com.healthtrace.common.security.SecurityConfig;
import com.healthtrace.common.web.ApiException;
import com.healthtrace.common.web.ErrorCode;
import com.healthtrace.common.web.ErrorResponseWriter;
import com.healthtrace.indicator.service.MetricDictionaryAdminService;
import com.healthtrace.profile.api.ProfileController;
import com.healthtrace.profile.service.ProfileService;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.Arguments;
import org.junit.jupiter.params.provider.MethodSource;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.webmvc.test.autoconfigure.WebMvcTest;
import org.springframework.context.annotation.Import;
import org.springframework.http.HttpMethod;
import org.springframework.http.MediaType;
import org.springframework.mock.web.MockHttpSession;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.authority.SimpleGrantedAuthority;
import org.springframework.test.context.TestPropertySource;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.MvcResult;
import org.springframework.test.web.servlet.request.RequestPostProcessor;

import java.time.LocalDateTime;
import java.util.List;
import java.util.stream.Stream;

import static org.mockito.ArgumentMatchers.anyInt;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.BDDMockito.given;
import static org.mockito.BDDMockito.willThrow;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.authentication;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.delete;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.request;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.content;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/**
 * FR-018 管理员接口安全与契约测试：
 * 普通用户访问 /api/v1/admin/** → 403；管理员访问任何患者数据接口 → 403（ProblemDetail，HT-2004）；
 * 管理员白名单（当前账号）可用；邀请码有效天数校验、禁用 404/409；别名冲突 409。
 */
@WebMvcTest(controllers = {
        InvitationAdminController.class,
        MetricDictionaryAdminController.class,
        AccountController.class,
        ProfileController.class,
        CsrfController.class})
@Import({SecurityConfig.class, ErrorResponseWriter.class, ClockConfig.class})
@TestPropertySource(properties = {
        "SPRING_PROFILES_ACTIVE=test",
        "healthtrace.security.email-encryption-key=MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=",
        "healthtrace.security.email-index-key=ZmVkY2JhOTg3NjU0MzIxMGZlZGNiYTk4NzY1NDMyMTA="
})
class AdminWebTest {

    private static final String JSON = MediaType.APPLICATION_JSON_VALUE;
    private static final long ADMIN_ID = 1L;
    private static final long USER_ID = 7L;

    @Autowired
    private MockMvc mvc;

    @MockitoBean
    private InvitationAdminService invitationAdminService;
    @MockitoBean
    private MetricDictionaryAdminService metricDictionaryAdminService;
    @MockitoBean
    private AccountService accountService;
    @MockitoBean
    private ProfileService profileService;

    /** 与 SessionController 登录时授予的权限一致：ROLE_ + AccountRole。 */
    private static RequestPostProcessor as(long id, AccountRole role) {
        return authentication(new UsernamePasswordAuthenticationToken(new AccountPrincipal(id, role), null,
                List.of(new SimpleGrantedAuthority("ROLE_" + role.name()))));
    }

    private static RequestPostProcessor admin() {
        return as(ADMIN_ID, AccountRole.ADMIN);
    }

    private static RequestPostProcessor user() {
        return as(USER_ID, AccountRole.USER);
    }

    private String csrfToken(MockHttpSession session) throws Exception {
        MvcResult result = mvc.perform(get("/api/v1/csrf-token").session(session))
                .andExpect(status().isOk()).andReturn();
        return result.getResponse().getContentAsString().replaceAll(".*\"token\":\"([^\"]+)\".*", "$1");
    }

    // ---------- 普通用户不能进入管理接口 ----------

    static Stream<Arguments> adminEndpoints() {
        return Stream.of(
                Arguments.of(HttpMethod.GET, "/api/v1/admin/invitations"),
                Arguments.of(HttpMethod.POST, "/api/v1/admin/invitations"),
                Arguments.of(HttpMethod.DELETE, "/api/v1/admin/invitations/5"),
                Arguments.of(HttpMethod.GET, "/api/v1/admin/metric-dictionary"),
                Arguments.of(HttpMethod.GET, "/api/v1/admin/metric-dictionary/WBC"),
                Arguments.of(HttpMethod.POST, "/api/v1/admin/metric-dictionary/WBC/aliases"),
                Arguments.of(HttpMethod.DELETE, "/api/v1/admin/metric-dictionary/WBC/aliases/3"));
    }

    @ParameterizedTest(name = "普通用户 {0} {1} → 403")
    @MethodSource("adminEndpoints")
    void normalUserCannotUseAdminEndpoints(HttpMethod method, String path) throws Exception {
        MockHttpSession session = new MockHttpSession();
        String token = csrfToken(session);
        mvc.perform(request(method, path).with(user()).session(session).header("X-CSRF-TOKEN", token)
                        .contentType(JSON).content("{\"validDays\":7,\"alias\":\"x\"}"))
                .andExpect(status().isForbidden())
                .andExpect(content().contentTypeCompatibleWith(MediaType.APPLICATION_PROBLEM_JSON))
                .andExpect(jsonPath("$.code").value("HT-2004"));
        verifyNoInteractions(invitationAdminService, metricDictionaryAdminService);
    }

    @Test
    void anonymousAdminRequestIs401() throws Exception {
        mvc.perform(get("/api/v1/admin/invitations"))
                .andExpect(status().isUnauthorized())
                .andExpect(jsonPath("$.code").value("HT-2001"));
    }

    // ---------- 管理员不能访问患者数据（白名单之外一律 403） ----------

    static Stream<Arguments> patientEndpoints() {
        return Stream.of(
                Arguments.of(HttpMethod.GET, "/api/v1/patient-profiles/current"),
                Arguments.of(HttpMethod.POST, "/api/v1/patient-profiles"),
                Arguments.of(HttpMethod.GET, "/api/v1/patient-profiles/3/reports"),
                Arguments.of(HttpMethod.GET, "/api/v1/patient-profiles/3/report-groups"),
                Arguments.of(HttpMethod.GET, "/api/v1/patient-profiles/3/trends"),
                Arguments.of(HttpMethod.GET, "/api/v1/patient-profiles/3/metrics"),
                Arguments.of(HttpMethod.GET, "/api/v1/patient-profiles/3/metric-summaries"),
                Arguments.of(HttpMethod.GET, "/api/v1/patient-profiles/3/followed-metrics"),
                Arguments.of(HttpMethod.GET, "/api/v1/patient-profiles/3/temporary-metrics"),
                Arguments.of(HttpMethod.GET, "/api/v1/patient-profiles/3/visits"),
                Arguments.of(HttpMethod.GET, "/api/v1/patient-profiles/3/timeline"),
                Arguments.of(HttpMethod.GET, "/api/v1/reports/9"),
                Arguments.of(HttpMethod.PATCH, "/api/v1/reports/9"),
                Arguments.of(HttpMethod.DELETE, "/api/v1/reports/9"),
                Arguments.of(HttpMethod.GET, "/api/v1/reports/9/draft"),
                Arguments.of(HttpMethod.GET, "/api/v1/reports/9/revisions"),
                Arguments.of(HttpMethod.GET, "/api/v1/reports/9/visits"),
                Arguments.of(HttpMethod.GET, "/api/v1/photos/9/access"),
                Arguments.of(HttpMethod.GET, "/api/v1/visits/9"),
                Arguments.of(HttpMethod.GET, "/api/v1/report-comparisons"),
                Arguments.of(HttpMethod.GET, "/api/v1/metric-definitions"),
                Arguments.of(HttpMethod.POST, "/api/v1/account-closure"),
                // 未来新增的接口也默认拒绝（白名单兜底）
                Arguments.of(HttpMethod.GET, "/api/v1/some-future-endpoint"));
    }

    @ParameterizedTest(name = "管理员 {0} {1} → 403")
    @MethodSource("patientEndpoints")
    void adminCannotAccessPatientData(HttpMethod method, String path) throws Exception {
        MockHttpSession session = new MockHttpSession();
        String token = csrfToken(session);
        mvc.perform(request(method, path).with(admin()).session(session).header("X-CSRF-TOKEN", token)
                        .contentType(JSON).content("{}"))
                .andExpect(status().isForbidden())
                .andExpect(content().contentTypeCompatibleWith(MediaType.APPLICATION_PROBLEM_JSON))
                .andExpect(jsonPath("$.code").value("HT-2004"))
                .andExpect(jsonPath("$.status").value(403));
        verifyNoInteractions(profileService);
    }

    @Test
    void sameEndpointStillWorksForNormalUser() throws Exception {
        // 对照：普通用户访问同一接口进入控制器（证明 403 来自管理员规则而不是路由缺失）
        given(profileService.getCurrentProfile(USER_ID)).willThrow(new ApiException(ErrorCode.RESOURCE_NOT_FOUND));
        mvc.perform(get("/api/v1/patient-profiles/current").with(user()))
                .andExpect(status().isNotFound());
        verify(profileService).getCurrentProfile(USER_ID);
    }

    @Test
    void adminCanReadOwnAccount() throws Exception {
        given(accountService.getAccount(ADMIN_ID)).willReturn(
                new AccountView(ADMIN_ID, "admin@example.test", true, AccountStatus.ACTIVE, AccountRole.ADMIN));
        mvc.perform(get("/api/v1/accounts/me").with(admin()))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.role").value("ADMIN"));
    }

    // ---------- 邀请码 ----------

    @Test
    void adminCreatesInvitation() throws Exception {
        LocalDateTime expires = LocalDateTime.of(2026, 12, 4, 10, 0);
        given(invitationAdminService.createInvitation(ADMIN_ID, 7))
                .willReturn(new InvitationAdminController.InvitationCreatedView(5L, "plain-token", expires));
        MockHttpSession session = new MockHttpSession();
        String token = csrfToken(session);
        mvc.perform(post("/api/v1/admin/invitations").with(admin()).session(session)
                        .header("X-CSRF-TOKEN", token).contentType(JSON).content("{\"validDays\":7}"))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.id").value(5))
                .andExpect(jsonPath("$.plainToken").value("plain-token"));
    }

    @ParameterizedTest(name = "validDays={0} → 400")
    @ValueSource(strings = {"0", "-1", "366", "null"})
    void invalidValidDaysRejected(String days) throws Exception {
        MockHttpSession session = new MockHttpSession();
        String token = csrfToken(session);
        mvc.perform(post("/api/v1/admin/invitations").with(admin()).session(session)
                        .header("X-CSRF-TOKEN", token).contentType(JSON).content("{\"validDays\":" + days + "}"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.code").value("HT-1001"));
        verify(invitationAdminService, never()).createInvitation(anyLong(), anyInt());
    }

    @Test
    void createWithoutCsrfRejected() throws Exception {
        mvc.perform(post("/api/v1/admin/invitations").with(admin()).contentType(JSON).content("{\"validDays\":7}"))
                .andExpect(status().isForbidden())
                .andExpect(jsonPath("$.code").value("HT-2005"));
        verifyNoInteractions(invitationAdminService);
    }

    @Test
    void disableMissingInvitationIs404() throws Exception {
        willThrow(new ApiException(ErrorCode.RESOURCE_NOT_FOUND, "邀请码不存在"))
                .given(invitationAdminService).disableInvitation(99L, ADMIN_ID);
        MockHttpSession session = new MockHttpSession();
        String token = csrfToken(session);
        mvc.perform(delete("/api/v1/admin/invitations/99").with(admin()).session(session)
                        .header("X-CSRF-TOKEN", token))
                .andExpect(status().isNotFound())
                .andExpect(jsonPath("$.code").value("HT-3001"));
    }

    @Test
    void disableUsedInvitationIs409() throws Exception {
        willThrow(new ApiException(ErrorCode.OPERATION_NOT_ALLOWED, "邀请码已被使用，无法禁用"))
                .given(invitationAdminService).disableInvitation(5L, ADMIN_ID);
        MockHttpSession session = new MockHttpSession();
        String token = csrfToken(session);
        mvc.perform(delete("/api/v1/admin/invitations/5").with(admin()).session(session)
                        .header("X-CSRF-TOKEN", token))
                .andExpect(status().isConflict())
                .andExpect(jsonPath("$.code").value("HT-2004"));
    }

    @Test
    void disableUnusedInvitationIs204() throws Exception {
        MockHttpSession session = new MockHttpSession();
        String token = csrfToken(session);
        mvc.perform(delete("/api/v1/admin/invitations/5").with(admin()).session(session)
                        .header("X-CSRF-TOKEN", token))
                .andExpect(status().isNoContent());
        verify(invitationAdminService).disableInvitation(5L, ADMIN_ID);
    }

    // ---------- 字典别名 ----------

    @Test
    void addAliasReturns201() throws Exception {
        given(metricDictionaryAdminService.addAlias(ADMIN_ID, "WBC", "白血球", null))
                .willReturn(new MetricDictionaryAdminController.AliasView(80L, "白血球", null));
        MockHttpSession session = new MockHttpSession();
        String token = csrfToken(session);
        mvc.perform(post("/api/v1/admin/metric-dictionary/WBC/aliases").with(admin()).session(session)
                        .header("X-CSRF-TOKEN", token).contentType(JSON).content("{\"alias\":\"白血球\"}"))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.id").value(80))
                .andExpect(jsonPath("$.alias").value("白血球"));
    }

    @Test
    void conflictingAliasIs409() throws Exception {
        given(metricDictionaryAdminService.addAlias(ADMIN_ID, "RBC", "WBC", null))
                .willThrow(new ApiException(ErrorCode.OPERATION_NOT_ALLOWED, "该别名已被其他指标使用"));
        MockHttpSession session = new MockHttpSession();
        String token = csrfToken(session);
        mvc.perform(post("/api/v1/admin/metric-dictionary/RBC/aliases").with(admin()).session(session)
                        .header("X-CSRF-TOKEN", token).contentType(JSON).content("{\"alias\":\"WBC\"}"))
                .andExpect(status().isConflict())
                .andExpect(jsonPath("$.code").value("HT-2004"))
                .andExpect(jsonPath("$.detail").value("该别名已被其他指标使用"));
    }

    @Test
    void blankAliasIs400() throws Exception {
        MockHttpSession session = new MockHttpSession();
        String token = csrfToken(session);
        mvc.perform(post("/api/v1/admin/metric-dictionary/WBC/aliases").with(admin()).session(session)
                        .header("X-CSRF-TOKEN", token).contentType(JSON).content("{\"alias\":\"  \"}"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.code").value("HT-1001"));
        verifyNoInteractions(metricDictionaryAdminService);
    }

    @Test
    void deleteAliasReturns204() throws Exception {
        MockHttpSession session = new MockHttpSession();
        String token = csrfToken(session);
        mvc.perform(delete("/api/v1/admin/metric-dictionary/WBC/aliases/80").with(admin()).session(session)
                        .header("X-CSRF-TOKEN", token))
                .andExpect(status().isNoContent());
        verify(metricDictionaryAdminService).deleteAlias(ADMIN_ID, "WBC", 80L);
    }
}
