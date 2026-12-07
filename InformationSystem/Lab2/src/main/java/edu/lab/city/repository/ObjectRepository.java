package edu.lab.city.repository;

import edu.lab.city.domain.*;
import edu.lab.city.dto.Requests.Page;

import jakarta.persistence.*;

import org.springframework.stereotype.Repository;
import org.springframework.jdbc.core.JdbcTemplate;

import java.util.*;

@Repository
public class ObjectRepository {
    private final JdbcTemplate jdbc;

    @PersistenceContext
    private EntityManager em;

    public ObjectRepository(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    public void lockRegistryWrites() {
        // The Lab 1 revision triggers already update this row during each registry write.
        jdbc.queryForObject("select id from revision where id = 1 for update", Integer.class);
    }

    public boolean cityNameExists(String name, Long excludedId) {
        var query = em.createQuery(
            "select c.id from City c where c.name = :name"
                + (excludedId == null ? "" : " and c.id <> :id"), Long.class)
            .setParameter("name", name)
            .setMaxResults(1);
        if (excludedId != null) query.setParameter("id", excludedId);
        return !query.getResultList().isEmpty();
    }

    public boolean coordinatesExist(Long x, double y, Long excludedId) {
        var query = em.createQuery(
            "select c.id from Coordinates c where c.x = :x and c.y = :y"
                + (excludedId == null ? "" : " and c.id <> :id"), Long.class)
            .setParameter("x", x)
            .setParameter("y", y)
            .setMaxResults(1);
        if (excludedId != null) query.setParameter("id", excludedId);
        return !query.getResultList().isEmpty();
    }

    public <T> T find(Class<T> type, long id) {
        return em.find(type, id);
    }

    public <T> T insert(T object) {
        em.persist(object);
        em.flush();
        return object;
    }

    public void remove(Object object) {
        em.remove(object);
        em.flush();
    }

    public void flush() {
        em.flush();
    }

    public <T> List<T> all(Class<T> type) {
        return em.createQuery("select o from " + type.getSimpleName() + " o order by o.id", type)
            .getResultList();
    }

    public Page<City> cities(
        int page, int size, String column, String value, String sort, boolean desc) {
        Map<String, String> fields = Map.of(
            "name", "c.name",
            "governorName", "h.name",
            "climate", "c.climate",
            "government", "c.government",
            "standardOfLiving", "c.standardOfLiving",
            "id", "c.id"
        );
        if (!fields.containsKey(sort)
            || (!column.isEmpty() && (!fields.containsKey(column) || column.equals("id")))) {
            throw new IllegalArgumentException("Unknown string column or sort field");
        }
        String from = " from City c left join c.governor h";
        Object parameter = value;
        String where = "";
        if (!column.isEmpty()) {
            try {
                parameter = switch (column) {
                    case "climate" -> Climate.valueOf(value);
                    case "government" -> Government.valueOf(value);
                    case "standardOfLiving" -> StandardOfLiving.valueOf(value);
                    default -> value;
                };
            } catch (IllegalArgumentException ex) {
                return new Page<>(List.of(), 0, page, size);
            }
            where = " where " + fields.get(column) + " = :value";
        }
        var count = em.createQuery("select count(c)" + from + where, Long.class);
        String orderBy = " order by " + fields.get(sort) + (desc ? " desc" : " asc")
            + (sort.equals("id") ? "" : ", c.id asc");
        var query = em.createQuery("select c" + from + where + orderBy, City.class);
        if (!where.isEmpty()) {
            count.setParameter("value", parameter);
            query.setParameter("value", parameter);
        }
        var items = query.setFirstResult(page * size).setMaxResults(size).getResultList();
        return new Page<>(items, count.getSingleResult(), page, size);
    }
}
