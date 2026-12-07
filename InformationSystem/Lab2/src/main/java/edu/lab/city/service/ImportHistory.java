package edu.lab.city.service;

import edu.lab.city.dto.Requests.Page;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.security.core.Authentication;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;

import java.time.LocalDateTime;
import java.util.List;

@Service
public class ImportHistory {
    public record Operation(long id, String username, LocalDateTime startedAt,
                            String status, Integer createdCount) {}

    private final JdbcTemplate jdbc;

    public ImportHistory(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    @Transactional(propagation = Propagation.REQUIRES_NEW)
    public long start(String username) {
        return jdbc.queryForObject(
            "insert into import_history (username) values (?) returning id", Long.class, username);
    }

    @Transactional(propagation = Propagation.REQUIRES_NEW)
    public void finish(long id, Integer createdCount) {
        String status = createdCount == null ? "FAILED" : "SUCCEEDED";
        int updated = jdbc.update(
            "update import_history set status = ?, created_count = ? where id = ? and status = 'IN_PROGRESS'",
            status, createdCount, id);
        if (updated != 1) throw new IllegalStateException("Import operation is not pending: " + id);
    }

    @Transactional(readOnly = true)
    public Page<Operation> list(Authentication user, int page, int size, boolean desc) {
        if (page < 0 || size < 1 || size > 100) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Недопустимые параметры страницы.");
        }
        boolean admin = user.getAuthorities().stream().anyMatch(a -> a.getAuthority().equals("ROLE_ADMIN"));
        String scope = admin ? "" : " where username = ?";
        List<Object> args = new java.util.ArrayList<>();
        if (!admin) args.add(user.getName());
        long total = jdbc.queryForObject("select count(*) from import_history" + scope, Long.class, args.toArray());
        args.add(size);
        args.add((long) page * size);
        var rows = jdbc.query(
            "select id, username, started_at, status, created_count from import_history"
                + scope + " order by id " + (desc ? "desc" : "asc") + " limit ? offset ?",
            (row, index) -> new Operation(row.getLong("id"), row.getString("username"),
                row.getObject("started_at", LocalDateTime.class), row.getString("status"),
                row.getObject("created_count", Integer.class)),
            args.toArray());
        return new Page<>(rows, total, page, size);
    }
}
