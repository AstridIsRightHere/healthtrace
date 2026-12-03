package com.healthtrace.account.service;

import com.healthtrace.account.domain.AccountRole;
import com.healthtrace.account.domain.AccountStatus;

/**
 * 返回给账号本人的视图。不含密码哈希、索引或内部时间戳。
 * role 供前端决定登录后进入管理控制台还是患者首页（FR-018）。
 */
public record AccountView(long id, String email, boolean emailVerified, AccountStatus status, AccountRole role) {
}
