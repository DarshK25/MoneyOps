# Backend Dockerfile - Spring Boot (Java 17)
# Multi-stage: build with Maven, run with slim JRE.
FROM maven:3.9-eclipse-temurin-17 AS builder
WORKDIR /app
COPY pom.xml .
RUN mvn dependency:go-offline -B
COPY src ./src
RUN mvn package -DskipTests -B

FROM eclipse-temurin:17-jre-alpine
WORKDIR /app
COPY --from=builder /app/target/*.jar app.jar
EXPOSE 8000
ENTRYPOINT ["sh", "-c", "exec java -Dserver.port=${PORT:-8000} -jar app.jar"]
