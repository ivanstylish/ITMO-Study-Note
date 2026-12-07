package edu.lab.city;

import static org.assertj.core.api.Assertions.*;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.*;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

import com.fasterxml.jackson.databind.*;

import org.junit.jupiter.api.*;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.MediaType;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.mock.web.MockHttpSession;
import org.springframework.mock.web.MockMultipartFile;
import org.springframework.test.context.*;
import org.springframework.test.web.servlet.*;

import java.util.*;

// @SpringBootTest：启动 Spring Boot 测试上下文，连接专门的测试数据库。
@SpringBootTest
// @AutoConfigureMockMvc：自动配置 MockMvc，通过模拟 HTTP 请求验证控制器与安全过滤器。
@AutoConfigureMockMvc
class PostgresIntegrationTest {
    // @Autowired：从测试容器注入所需组件，无需手动创建。
    @Autowired
    MockMvc mvc;
    @Autowired
    ObjectMapper json;
    @Autowired
    JdbcTemplate jdbc;

    // @DynamicPropertySource：为测试动态提供连接配置，确保使用 TEST_DB_URL 指定的独立数据库。
    @DynamicPropertySource
    static void database(DynamicPropertyRegistry r) {
        r.add("spring.datasource.url", () -> {
            String url = Objects.requireNonNull(System.getenv("TEST_DB_URL"));
            if (!url.matches("jdbc:postgresql://[^/]+/city_lab2_test(?:\\?.*)?")) {
                throw new IllegalArgumentException("TEST_DB_URL must point to the disposable city_lab2_test database.");
            }
            return url;
        });
        String schema = System.getenv().getOrDefault("TEST_DB_SCHEMA", "lab1_info");
        if (!schema.matches("lab1_info|lab2_it_[a-z0-9_]+")) {
            throw new IllegalArgumentException("Invalid integration-test schema.");
        }
        r.add("spring.datasource.hikari.schema", () -> schema);
        r.add("spring.flyway.schemas", () -> schema);
        r.add("spring.flyway.default-schema", () -> schema);
        r.add(
            "spring.datasource.username", () -> System.getenv().getOrDefault("TEST_DB_USER", "lab_test"));
        r.add(
            "spring.datasource.password", () -> System.getenv().getOrDefault("TEST_DB_PASSWORD", ""));
    }

    // @BeforeEach：每个测试开始前执行准备工作；这里会清理测试表。
    @BeforeEach
    void clear() {
        // integrationTest requires explicit TEST_DB_URL; never point it to a working database.
        jdbc.execute(
            "TRUNCATE import_history, city, human, coordinates,"
            + " app_user RESTART IDENTITY");
    }

    JsonNode read(MvcResult result) throws Exception {
        return json.readTree(result.getResponse().getContentAsString());
    }

    JsonNode create(String type, Object body) throws Exception {
        return read(mvc.perform(post("/api/" + type)
                .with(user("student"))
                .with(csrf())
                .contentType(MediaType.APPLICATION_JSON)
                .content(json.writeValueAsString(body)))
            .andExpect(status().isOk())
            .andReturn());
    }

    Map<String, Object> city(String name, String point, double area, Long height, String date) {
        Map<String, Object> c = new LinkedHashMap<>();
        c.put("name", name);
        c.put("coordinatesId", point);
        c.put("area", area);
        c.put("population", "9007199254740993");
        c.put("capital", false);
        c.put("metersAboveSeaLevel", height);
        c.put("standardOfLiving", "LOW");
        c.put("establishmentDate", date);
        return c;
    }

    JsonNode point(long x, double y) throws Exception {
        return create("coordinates", Map.of("x", Long.toString(x), "y", y));
    }

    JsonNode operation(String name) throws Exception {
        return read(mvc.perform(get("/api/operations/" + name).with(user("student")))
            .andExpect(status().isOk())
            .andReturn())
            .get("value");
    }

    // @Test：标记一个由 JUnit 执行的测试方法。
    @Test
    void registrationPersistsHashAndAllowsOnlyRegisteredLogins() throws Exception {
        mvc.perform(post("/login")
            .with(csrf())
            .param("username", "new_member")
            .param("password", "Password123"))
            .andExpect(status().isUnauthorized());
        var registration = Map.of(
            "username", "New_Member",
            "password", "Password123",
            "confirmation", "Password123");
        mvc.perform(post("/auth/register")
            .with(csrf())
            .contentType(MediaType.APPLICATION_JSON)
            .content(json.writeValueAsString(registration)))
            .andExpect(status().isOk());
        String hash = jdbc.queryForObject("select password_hash from app_user where username='new_member'",
            String.class);
        assertThat(hash).startsWith("$2a$").isNotEqualTo("Password123");
        var loggedIn = mvc.perform(post("/login")
            .with(csrf())
            .param("username", "NEW_MEMBER")
            .param("password", "Password123"))
            .andExpect(status().isOk())
            .andReturn();
        mvc.perform(get("/api/cities")
            .session((org.springframework.mock.web.MockHttpSession) loggedIn.getRequest().getSession(false)))
            .andExpect(status().isOk());
        mvc.perform(post("/login")
            .with(csrf())
            .param("username", "new_member")
            .param("password", "wrong"))
            .andExpect(status().isUnauthorized());
        mvc.perform(post("/auth/register")
            .with(csrf())
            .contentType(MediaType.APPLICATION_JSON)
            .content(json.writeValueAsString(registration)))
            .andExpect(status().isConflict());
    }

    @Test
    void registrationRequiresCsrfValidFieldsAndMatchingPasswords() throws Exception {
        String valid = json.writeValueAsString(Map.of(
                "username", "valid_user",
                "password", "Password123",
                "confirmation", "Password123"));
        mvc.perform(post("/auth/register").contentType(MediaType.APPLICATION_JSON).content(valid))
            .andExpect(status().isForbidden());
        mvc.perform(post("/auth/register")
            .with(csrf())
            .contentType(MediaType.APPLICATION_JSON)
            .content(json.writeValueAsString(Map.of(
                "username", "x",
                "password", "short",
                "confirmation", "short"))))
            .andExpect(status().isBadRequest());
        mvc.perform(post("/auth/register")
            .with(csrf())
            .contentType(MediaType.APPLICATION_JSON)
            .content(json.writeValueAsString(Map.of(
                "username", "valid_user",
                "password", "Password123",
                "confirmation", "Different"))))
            .andExpect(status().isBadRequest());
        assertThat(jdbc.queryForObject("select count(*) from app_user", Long.class))
            .isZero();
    }

    @Test
    void loginAssetsArePublicAndContainNoDemoAccountRequirement() throws Exception {
        mvc.perform(get("/login")).andExpect(status().isOk()).andExpect(forwardedUrl("/auth.html"));
        mvc.perform(get("/auth.html")).andExpect(status().isOk());
        mvc.perform(get("/auth/csrf"))
            .andExpect(status().isOk())
            .andExpect(jsonPath("$.token").isNotEmpty());
        mvc.perform(get("/images/cities/shanghai.jpg")).andExpect(status().isOk());
    }

    @Test
    void usesEclipseLinkAndRejectsAnonymousAndMissingCsrf() throws Exception {
        assertThat(jdbc.queryForObject("select count(*) from city", Long.class)).isZero();
        mvc.perform(get("/api/cities")).andExpect(status().isUnauthorized());
        mvc.perform(post("/api/coordinates")
            .with(user("student"))
            .contentType(MediaType.APPLICATION_JSON)
            .content("{\"x\":0,\"y\":0}"))
            .andExpect(status().isForbidden());
    }

    @Test
    void crudRelationsRevisionAndConflict() throws Exception {
        String before = read(mvc.perform(get("/api/revision").with(user("student2"))).andReturn())
            .get("revision")
            .asText();
        var p = point(3, 4);
        var h = create(
            "humans", Map.of(
                "name", "Ivan",
                "age", 42,
                "height", 180,
                "birthday", "1990-01-02T03:04:05+03:00[Europe/Moscow]"));
        var input = city("Alpha", p.get("id").asText(), 100, 12L, "2000-01-01T00:00:00");
        input.put("governorId", h.get("id").asText());
        var c = create("cities", input);
        String id = c.get("id").asText();
        assertThat(c.get("population").asText()).isEqualTo("9007199254740993");
        assertThat(c.get("creationDate").asText())
            .isEqualTo(java.time.LocalDate.now(java.time.ZoneOffset.UTC).toString());
        var seen = read(mvc.perform(get("/api/cities/" + id).with(user("student2")))
            .andExpect(status().isOk())
            .andReturn());
        assertThat(seen.at("/governor/name").asText()).isEqualTo("Ivan");
        assertThat(seen.at("/coordinates/x").asText()).isEqualTo("3");
        String after = read(mvc.perform(get("/api/revision").with(user("student2"))).andReturn())
            .get("revision")
            .asText();
        assertThat(after).isNotEqualTo(before);
        mvc.perform(delete("/api/coordinates/" + p.get("id").asText())
            .param("version", p.get("version").asText())
            .with(user("student"))
            .with(csrf()))
            .andExpect(status().isConflict());
        mvc.perform(delete("/api/humans/" + h.get("id").asText())
            .param("version", h.get("version").asText())
            .with(user("student"))
            .with(csrf()))
            .andExpect(status().isConflict());
        input.put("name", "Beta");
        input.put("version", c.get("version").asText());
        mvc.perform(put("/api/cities/" + id)
            .with(user("student"))
            .with(csrf())
            .contentType(MediaType.APPLICATION_JSON)
            .content(json.writeValueAsString(input)))
            .andExpect(status().isOk());
        mvc.perform(put("/api/cities/" + id)
            .with(user("student2"))
            .with(csrf())
            .contentType(MediaType.APPLICATION_JSON)
            .content(json.writeValueAsString(input)))
            .andExpect(status().isConflict());
        var latest = read(mvc.perform(get("/api/cities/" + id).with(user("student2"))).andReturn());
        mvc.perform(delete("/api/cities/" + id)
            .param("version", latest.get("version").asText())
            .with(user("student"))
            .with(csrf()))
            .andExpect(status().isOk());
        mvc.perform(get("/api/cities/" + id).with(user("student2")))
            .andExpect(status().isNotFound());
        mvc.perform(delete("/api/coordinates/" + p.get("id").asText())
            .param("version", p.get("version").asText())
            .with(user("student"))
            .with(csrf()))
            .andExpect(status().isOk());
    }

    @Test
    void allFiveFunctionsAndExactFilter() throws Exception {
        var origin = point(0, 0);
        var end = point(3, 4);
        create("cities", city("Alpha", origin.get("id").asText(), 1, 0L, "1900-01-01T00:00:00"));
        create("cities", city("Alphabet", end.get("id").asText(), 2, 12L, "2000-01-01T00:00:00"));
        create("cities", city("100%_town", origin.get("id").asText(), 2, null, null));
        assertThat(operation("average").asDouble()).isEqualTo(6);
        assertThat(operation("groups").size()).isEqualTo(2);
        assertThat(operation("extremes").asDouble()).isEqualTo(13);
        assertThat(operation("newest").asDouble()).isEqualTo(13);
        var search = read(mvc.perform(get("/api/operations/substring")
                .param("needle", "%_")
                .with(user("student")))
            .andExpect(status().isOk())
            .andReturn());
        assertThat(search.get("value").size()).isEqualTo(1);
        var exact = read(mvc.perform(get("/api/cities")
                .param("column", "name")
                .param("value", "Alpha")
                .with(user("student")))
            .andExpect(status().isOk())
            .andReturn());
        assertThat(exact.get("total").asLong()).isEqualTo(1);
        var page = read(mvc.perform(get("/api/cities")
                .param("page", "1")
                .param("size", "1")
                .param("sort", "name")
                .with(user("student")))
            .andReturn());
        assertThat(page.get("items").size()).isEqualTo(1);
        assertThat(page.at("/items/0/name").asText()).isEqualTo("Alpha");
        mvc.perform(get("/api/cities").param("sort", "name; DROP TABLE city").with(user("student")))
            .andExpect(status().isBadRequest());
    }

    @Test
    void nullsMissingElevationAndSameCity() throws Exception {
        assertThat(operation("average").isNull()).isTrue();
        assertThat(operation("extremes").isNull()).isTrue();
        assertThat(operation("newest").isNull()).isTrue();
        assertThat(operation("groups").size()).isZero();
        var p = point(0, 0);
        create("cities", city("Unknown", p.get("id").asText(), 1, null, "2000-01-01T00:00:00"));
        assertThat(operation("extremes").asDouble()).isZero();
        mvc.perform(get("/api/operations/newest").with(user("student")))
            .andExpect(status().isUnprocessableEntity());
        create("cities", city("Known", p.get("id").asText(), 2, 0L, null));
        mvc.perform(get("/api/operations/extremes").with(user("student")))
            .andExpect(status().isUnprocessableEntity());
    }

    @Test
    void validatesBothHttpAndDirectDatabaseWrites() throws Exception {
        mvc.perform(post("/api/coordinates")
            .with(user("student"))
            .with(csrf())
            .contentType(MediaType.APPLICATION_JSON)
            .content("{\"x\":1,\"y\":-531}"))
            .andExpect(status().isBadRequest())
            .andExpect(jsonPath("$.fields.y").exists());
        assertThatThrownBy(() -> jdbc.update("insert into coordinates(x,y) values(1,-531)"))
            .isInstanceOf(org.springframework.dao.DataIntegrityViolationException.class);
        assertThatThrownBy(() -> jdbc.update("insert into coordinates(x,y) values(1,'NaN')"))
            .isInstanceOf(org.springframework.dao.DataIntegrityViolationException.class);
        assertThatThrownBy(() -> jdbc.update(
                "insert into human(name,age,height)"
                + " values('Ivan',0,180)"))
            .isInstanceOf(org.springframework.dao.DataIntegrityViolationException.class);
        var p = point(Long.MAX_VALUE, 0);
        assertThat(p.get("x").asText()).isEqualTo(Long.toString(Long.MAX_VALUE));
        var c = create("cities", city("Safe", p.get("id").asText(), 1, 0L, null));
        assertThatThrownBy(() -> jdbc.update(
                "update city set creation_date = '2000-01-01'"
                + " where id = ?",
                c.get("id").asLong()))
            .isInstanceOf(org.springframework.dao.DataIntegrityViolationException.class);
    }

    @Test
    void importCommitsOrRollsBackAllObjectsAndScopesHistoryByRole() throws Exception {
        var alice = registeredSession("import_alice", false);
        var bob = registeredSession("import_bob", false);
        var admin = registeredSession("import_admin", true);
        mvc.perform(get("/api/session").session(alice)).andExpect(jsonPath("$.admin").value(false));
        mvc.perform(get("/api/session").session(admin)).andExpect(jsonPath("$.admin").value(true));
        mvc.perform(multipart("/api/imports").file(sample("valid.json")).session(alice).with(csrf()))
            .andExpect(status().isCreated()).andExpect(jsonPath("$.createdCount").value(2));
        assertThat(count("city")).isEqualTo(2);
        assertThat(count("coordinates")).isEqualTo(2);
        assertThat(count("human")).isEqualTo(1);
        mvc.perform(multipart("/api/imports").file(sample("bad-fields.json")).session(bob).with(csrf()))
            .andExpect(status().isBadRequest());
        mvc.perform(multipart("/api/imports").file(sample("bad-nested.json")).session(bob).with(csrf()))
            .andExpect(status().isBadRequest());
        mvc.perform(multipart("/api/imports").file(sample("duplicate.json")).session(bob).with(csrf()))
            .andExpect(status().isConflict());
        assertThat(count("city")).isEqualTo(2);
        assertThat(count("coordinates")).isEqualTo(2);
        assertThat(count("human")).isEqualTo(1);
        mvc.perform(get("/api/imports").session(alice).param("username", "import_bob"))
            .andExpect(status().isOk()).andExpect(jsonPath("$.items.length()").value(1))
            .andExpect(jsonPath("$.items[0].username").value("import_alice"))
            .andExpect(jsonPath("$.items[0].status").value("SUCCEEDED"))
            .andExpect(jsonPath("$.items[0].createdCount").value(2));
        mvc.perform(get("/api/imports").session(bob))
            .andExpect(status().isOk()).andExpect(jsonPath("$.items.length()").value(3))
            .andExpect(jsonPath("$.items[0].status").value("FAILED"))
            .andExpect(jsonPath("$.items[0].createdCount").isEmpty());
        mvc.perform(get("/api/imports").session(admin))
            .andExpect(status().isOk()).andExpect(jsonPath("$.items.length()").value(4));
        mvc.perform(get("/api/imports").session(admin).param("size", "2").param("page", "1"))
            .andExpect(jsonPath("$.total").value(4)).andExpect(jsonPath("$.items[0].id").value("3"))
            .andExpect(jsonPath("$.items[1].id").value("4"));
        mvc.perform(get("/api/imports").session(admin).param("size", "2").param("page", "1").param("desc", "true"))
            .andExpect(jsonPath("$.items[0].id").value("2")).andExpect(jsonPath("$.items[1].id").value("1"));
        mvc.perform(get("/api/imports").session(bob).param("size", "1").param("page", "1"))
            .andExpect(jsonPath("$.total").value(3)).andExpect(jsonPath("$.items[0].id").value("3"));
        mvc.perform(get("/api/imports").session(bob).param("size", "1").param("desc", "true"))
            .andExpect(jsonPath("$.items[0].id").value("4"));
        mvc.perform(get("/api/imports")).andExpect(status().isUnauthorized());
    }

    @Test
    void coordinatesMatchExactPairsOnCreateAndUpdate() throws Exception {
        var first = point(100, 0);
        var second = point(100, 300);
        point(200, 0);
        mvc.perform(post("/api/coordinates").with(user("student")).with(csrf())
                .contentType(MediaType.APPLICATION_JSON).content("{\"x\":100,\"y\":-0.0}"))
            .andExpect(status().isConflict());
        var body = Map.of("x", 100, "y", -0.0, "version", second.get("version").asText());
        mvc.perform(put("/api/coordinates/" + second.get("id").asText()).with(user("student")).with(csrf())
                .contentType(MediaType.APPLICATION_JSON).content(json.writeValueAsString(body)))
            .andExpect(status().isConflict());
        mvc.perform(put("/api/coordinates/" + first.get("id").asText()).with(user("student")).with(csrf())
                .contentType(MediaType.APPLICATION_JSON).content(json.writeValueAsString(
                    Map.of("x", 100, "y", -0.0, "version", first.get("version").asText()))))
            .andExpect(status().isOk());
        assertThat(count("coordinates")).isEqualTo(3);
    }

    @Test
    void duplicateCoordinatesRollBackTheWholeImport() throws Exception {
        var alice = registeredSession("import_alice", false);
        var rows = json.readTree(sample("valid.json").getBytes());
        ((com.fasterxml.jackson.databind.node.ObjectNode) rows.get(1)).set("coordinates", rows.get(0).get("coordinates"));
        var file = new MockMultipartFile("file", "duplicates.json", "application/json", json.writeValueAsBytes(rows));
        mvc.perform(multipart("/api/imports").file(file).session(alice).with(csrf()))
            .andExpect(status().isConflict())
            .andExpect(jsonPath("$.message").value("Запись 2. Такие координаты уже существуют."));
        assertThat(count("city")).isZero();
        assertThat(count("coordinates")).isZero();
        assertThat(count("human")).isZero();
        mvc.perform(get("/api/imports").session(alice))
            .andExpect(jsonPath("$.items[0].status").value("FAILED"))
            .andExpect(jsonPath("$.items[0].createdCount").isEmpty());
    }

    private MockHttpSession registeredSession(String username, boolean admin) throws Exception {
        String password = "Lab2TestOnly!";
        mvc.perform(post("/auth/register").with(csrf()).contentType(MediaType.APPLICATION_JSON)
                .content(json.writeValueAsString(Map.of("username", username, "password", password,
                    "confirmation", password))))
            .andExpect(status().isOk());
        if (admin) jdbc.update("update app_user set is_admin = true where username = ?", username);
        return (MockHttpSession) mvc.perform(post("/login").with(csrf())
                .param("username", username).param("password", password))
            .andExpect(status().isOk()).andReturn().getRequest().getSession(false);
    }

    private MockMultipartFile sample(String name) throws Exception {
        return new MockMultipartFile("file", name, "application/json",
            java.nio.file.Files.readAllBytes(java.nio.file.Path.of("examples", name)));
    }

    private long count(String table) {
        return jdbc.queryForObject("select count(*) from " + table, Long.class);
    }
}
