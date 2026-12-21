// Роль — членство пользователя в сущности Role; атрибуты — у User и Note; час — в context.
permit (principal, action == Action::"read", resource)
when { resource.owner == principal };

permit (principal in Role::"admin", action == Action::"read", resource);

permit (principal, action == Action::"edit", resource)
when { resource.owner == principal };

permit (principal in Role::"editor", action == Action::"edit", resource)
when { principal.dept == resource.dept };

permit (principal in Role::"admin", action == Action::"delete", resource);

forbid (principal, action, resource)
when { principal.tenant != resource.tenant };

forbid (principal, action == Action::"edit", resource)
when { context.hour < 9 || context.hour >= 19 };
