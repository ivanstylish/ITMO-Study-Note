package edu.lab.city.web;

import org.springframework.context.annotation.Profile;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.Map;

@Profile("jmeter")
@RestController
public class TestTargetController {
    private final JdbcTemplate jdbc;

    public TestTargetController(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    @GetMapping("/auth/test-target")
    public Map<String, Object> target() {
        return jdbc.queryForMap("select current_database() as database, current_schema() as schema,"
            + " inet_server_port() as port");
    }
}
